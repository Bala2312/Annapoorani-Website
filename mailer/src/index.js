// annapoorani-mailer: a minimal SMTP client over Cloudflare TCP sockets.
//
// POST /send  {"to": "...", "subject": "...", "text": "...", "html": "..."}
// Reached only through the API Worker's MAILER service binding (no public URL).
// Gmail: SMTP_HOST=smtp.gmail.com, SMTP_PORT=465 (implicit TLS), SMTP_USER is
// the Gmail address, SMTP_PASSWORD (secret) is its 16-letter app password.
import { connect } from "cloudflare:sockets";

const encoder = new TextEncoder();
const decoder = new TextDecoder();

function b64(text) {
  const bytes = encoder.encode(text);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(binary);
}

function wrap76(text) {
  return text.replace(/.{1,76}/g, "$&\r\n").trimEnd();
}

function headerWord(text) {
  return /^[\x20-\x7e]*$/.test(text) ? text : `=?UTF-8?B?${b64(text)}?=`;
}

function cleanAddress(value) {
  const address = String(value || "").trim();
  if (!/^[^\s@<>()",;:]+@[^\s@<>()",;:]+\.[^\s@<>()",;:]+$/.test(address) || address.length > 254) {
    throw new HttpError(400, "invalid recipient");
  }
  return address;
}

class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export function buildMessage({ from, fromName, to, subject, text, html, now = new Date() }) {
  const boundary = `ap-${crypto.randomUUID()}`;
  const domain = from.split("@")[1] || "localhost";
  const headers = [
    `From: ${headerWord(fromName)} <${from}>`,
    `To: <${to}>`,
    `Subject: ${headerWord(subject)}`,
    `Date: ${now.toUTCString().replace("GMT", "+0000")}`,
    `Message-ID: <${crypto.randomUUID()}@${domain}>`,
    "MIME-Version: 1.0",
  ];
  const textPart = wrap76(b64(text || ""));
  if (!html) {
    headers.push('Content-Type: text/plain; charset="UTF-8"', "Content-Transfer-Encoding: base64");
    return `${headers.join("\r\n")}\r\n\r\n${textPart}`;
  }
  headers.push(`Content-Type: multipart/alternative; boundary="${boundary}"`);
  return [
    headers.join("\r\n"),
    "",
    `--${boundary}`,
    'Content-Type: text/plain; charset="UTF-8"',
    "Content-Transfer-Encoding: base64",
    "",
    textPart,
    `--${boundary}`,
    'Content-Type: text/html; charset="UTF-8"',
    "Content-Transfer-Encoding: base64",
    "",
    wrap76(b64(html)),
    `--${boundary}--`,
  ].join("\r\n");
}

class SmtpSession {
  constructor(socket) {
    this.socket = socket;
    this.reader = socket.readable.getReader();
    this.writer = socket.writable.getWriter();
    this.buffer = "";
  }

  async reply() {
    // A reply ends at a line "NNN text" (a "NNN-" line means more follow).
    for (;;) {
      const lines = this.buffer.split("\r\n");
      for (let i = 0; i < lines.length - 1; i += 1) {
        if (/^\d{3} /.test(lines[i]) || /^\d{3}$/.test(lines[i])) {
          const text = lines.slice(0, i + 1).join("\n");
          this.buffer = lines.slice(i + 1).join("\r\n");
          return { code: Number(lines[i].slice(0, 3)), text };
        }
      }
      const { value, done } = await this.reader.read();
      if (done) throw new Error(`SMTP connection closed: ${this.buffer.slice(0, 200)}`);
      this.buffer += decoder.decode(value, { stream: true });
    }
  }

  async expect(codes, label) {
    const answer = await this.reply();
    if (!codes.includes(answer.code)) throw new Error(`SMTP ${label} failed: ${answer.text.slice(0, 300)}`);
    return answer;
  }

  async command(line, codes, label = line.split(" ")[0]) {
    await this.writer.write(encoder.encode(`${line}\r\n`));
    return this.expect(codes, label);
  }

  async close() {
    try { await this.writer.write(encoder.encode("QUIT\r\n")); } catch {}
    try { await this.socket.close(); } catch {}
  }
}

export async function sendMail(env, message) {
  const host = env.SMTP_HOST || "smtp.gmail.com";
  const port = Number(env.SMTP_PORT || 465);
  const user = env.SMTP_USER;
  const password = String(env.SMTP_PASSWORD || "").replace(/\s+/g, "");
  if (!user || !password) throw new HttpError(503, "mailer not configured");
  const to = cleanAddress(message.to);
  const secure = (env.SMTP_SECURE || "on") === "on";
  const socket = connect({ hostname: host, port }, { secureTransport: secure ? "on" : "off", allowHalfOpen: false });
  const smtp = new SmtpSession(socket);
  try {
    await smtp.expect([220], "greeting");
    await smtp.command("EHLO annapoorani.workers.dev", [250]);
    await smtp.command(`AUTH PLAIN ${b64(`\u0000${user}\u0000${password}`)}`, [235], "AUTH");
    await smtp.command(`MAIL FROM:<${user}>`, [250]);
    await smtp.command(`RCPT TO:<${to}>`, [250, 251]);
    await smtp.command("DATA", [354]);
    const body = buildMessage({
      from: user,
      fromName: env.FROM_NAME || "Sri Annapoorani Veg Delight",
      to,
      subject: String(message.subject || "").slice(0, 300),
      text: String(message.text || ""),
      html: message.html ? String(message.html) : "",
    })
      .split("\r\n")
      .map((line) => (line.startsWith(".") ? `.${line}` : line))
      .join("\r\n");
    await smtp.writer.write(encoder.encode(`${body}\r\n.\r\n`));
    await smtp.expect([250], "message");
  } finally {
    await smtp.close();
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method !== "POST" || url.pathname !== "/send") {
      return new Response("Not found", { status: 404 });
    }
    let message;
    try {
      message = await request.json();
    } catch {
      return Response.json({ ok: false, error: "invalid json" }, { status: 400 });
    }
    try {
      await sendMail(env, message);
      return Response.json({ ok: true });
    } catch (error) {
      const status = error instanceof HttpError ? error.status : 502;
      // Never log the message body (it can hold a one-time code).
      console.log(`mail to ${String(message.to || "").replace(/^(.).*(@.*)$/, "$1***$2")} failed: ${error.message}`);
      return Response.json({ ok: false, error: error.message }, { status });
    }
  },
};
