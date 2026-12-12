# Annapoorani Website — Implementation Record

## 1. Purpose and scope

This document records the complete implemented behavior of the Sri Annapoorani Veg Delight website as of the latest source implementation.

The system is divided into:

- A public restaurant website.
- A public menu and checkout experience.
- Customer accounts and customer order history.
- Customer profiles, saved addresses and preferences.
- Admin and staff kitchen operations.
- Inventory, recipes, production, reconciliation and reporting.
- Authentication, authorization, audit, notifications, policies and configuration.

This is a FastAPI and SQLAlchemy application with server-rendered static HTML, Bootstrap-based CSS and vanilla JavaScript. PostgreSQL is intended for staging and production. SQLite is used for development and test isolation.

---

## 2. Technology stack

### Backend

- Python
- FastAPI
- SQLAlchemy 2.x
- Pydantic
- Alembic
- PostgreSQL for staging and production
- SQLite for development/test
- Redis-compatible rate-limit backend for deployable environments
- bcrypt password hashing
- HttpOnly session cookies
- Signed double-submit CSRF protection
- SMTP email delivery
- Optional Twilio SMS delivery
- Pandas, NumPy, scikit-learn, statsmodels and joblib for forecasting and learning

### Frontend

- HTML
- Bootstrap 5
- Custom CSS
- Vanilla JavaScript
- Local browser storage for cart and non-secret session profile
- FastAPI static-file delivery

### Operational integrations

- Dharun/AGMARKNET mandi-price provider
- Optional direct data.gov.in fallback
- Optional monitoring webhook
- Gmail SMTP
- Optional Twilio SMS
- SQLite/PostgreSQL backup utilities
- Windows Task Scheduler scripts

---

## 3. Public website pages

## 3.1 Home page

The home page includes:

- Brand and logo.
- Main public navigation.
- Hero message and restaurant presentation.
- Menu link.
- Event/contact link.
- Signature dish cards.
- Story and catering information.
- Footer links.

Navigation and cart state are handled by shared public JavaScript.

## 3.2 About page

The about page presents restaurant information and brand positioning.

## 3.3 Menu page

The menu page loads the currently published service through `/api/menu/today`.

Each menu card shows:

- Dish name.
- Description.
- Optional menu label.
- Dish image or fallback image.
- Unit price.
- Add-to-cart button.
- Orders-closed or unavailable-price state when applicable.

Customer-specific behavior:

- Logged-in customers see a `Profile` navigation link.
- Logged-in customers see a `My Orders` navigation link.
- Favorite dishes entered by the customer are matched by dish name.
- Matching menu cards display `Recommended for you`.
- Allergy notes are checked against dish names and recipe ingredients.
- Matching dishes display a small red allergy warning.
- Allergy warnings are reminders only and do not guarantee that a dish is allergy-safe.

The menu page allows dishes to be added to a browser cart. The cart stores dish ID, dish name and quantity in `localStorage`.

## 3.4 Checkout page

The checkout page reads the browser cart and loads:

- Public ordering configuration.
- GST rate.
- Delivery fee.
- Packaging fee.
- Service fee.
- Active menu items.
- Current unit prices.

Checkout behavior:

- Empty cart shows an empty-state and menu link.
- The item subtotal is calculated from current menu prices.
- GST is calculated from the configured GST percentage.
- Delivery and extra fees are displayed separately.
- Grand total is subtotal plus GST plus configured extra fees.
- Logged-in customer profiles load their default saved address.
- Customers may enter or change the delivery address manually.
- The name, phone and delivery address are required.
- Published policies must be accepted.
- A hidden honeypot field rejects automated submissions.
- Prices and menu availability are checked again before submission.
- Price changes require the customer to review the updated total.
- Menu closure prevents submission.
- The same effective public-ordering gate is used by checkout settings and order submission; deployable environments require deployment opt-in, admin opt-in, and manual payment/order-confirmation modes.
- Successful submission clears the cart and checkout details.
- Successful submission returns an order ID.
- It explicitly does not claim payment or confirmation was completed.

## 3.5 Customer checkout address

The checkout address may come from:

- The customer's default saved address.
- Any address field the customer manually enters.

Saved addresses are not silently substituted if the customer changes the address field.

## 3.6 Public policies page

The public policies page displays published text policies and policy PDF content managed through the admin Policies page.

## 3.7 Contact page

The contact page submits enquiries to the backend.

Contact behavior includes:

- Customer-entered name.
- Email.
- Phone.
- Subject.
- Message.
- Stored enquiry persistence.
- Authorized admin review.
- Honeypot protection where implemented.

The frontend does not send contact information to an external mail or SMS service without configured backend integration.

---

## 4. Authentication and accounts

## 4.1 Login

The login form accepts:

- Username.
- Email, for backend login identifier matching.
- Numeric user ID.
- Password.

Login creates:

- An HttpOnly session cookie.
- A readable signed CSRF cookie.
- A server-issued bearer token response for API compatibility.

Frontend bearer storage is removed. The frontend stores only the non-secret user profile in localStorage.

Login failures:

- Return a sanitized authentication error.
- Apply login IP and login identifier rate limits.
- Mark sessions no-store.
- Redirect expired sessions to login.

The customer login redirect is `/menu.html` unless a restricted same-origin redirect target was saved after an unauthorized page request.

The admin and staff login redirect is `/pages/dashboard.html`.

## 4.2 Logout

Logout:

- Calls the server logout endpoint.
- Increments the user's token version.
- Deletes the session cookie.
- Deletes the CSRF cookie.
- Clears the frontend profile and redirect state.
- Redirects to login.

## 4.3 Customer signup

Public signup creates a customer account only.

Required fields:

- Name.
- Unique username.
- Mobile number.
- Email address.
- Password.
- OTP.
- Verification channel.

Password requirements:

- Minimum 12 characters.
- Uppercase character.
- Lowercase character.
- Number.

Duplicate protection checks:

- Username.
- Email.
- Normalized mobile number.

The signup page supports:

- Email OTP.
- SMS OTP.

Email OTPs:

- Use Gmail SMTP when configured.
- Are hashed and never returned by normal production delivery.
- Expire after ten minutes.
- Use attempt limits.
- Use resend cooldown.

SMS OTPs:

- Use Twilio when configured.
- Use development/mock behavior only in development/test.
- Expose a development OTP only in development/test.
- Never expose a production OTP.
- Normalize phone numbers.
- Reject invalid short numbers.
- Expire and throttle attempts.

The registering customer must complete OTP verification before account activation.

Staff and administrator accounts must be provisioned by an existing administrator.

## 4.4 Roles and permissions

Built-in roles:

- Admin.
- Manager.
- Staff.
- Customer.
- Chef.
- Procurement.
- Scheduler.

Admin has wildcard permissions.

Customer permissions include:

- Menu.
- Orders.
- Notifications.

Customer pages:

- Profile.
- My Orders.
- Public menu.
- Checkout.
- Public policy/contact/about pages.

Staff, kitchen and owner pages are protected by permission checks.

Role-specific admin sidebar visibility is controlled by shared frontend logic and backend permission checks.

## 4.5 CSRF

Unsafe cookie-authenticated requests require:

- Matching CSRF cookie.
- Matching CSRF header.
- Valid signed CSRF token.

The API helper automatically reads the CSRF cookie and sends `X-CSRF-Token`.

---

## 5. Customer Profile

The customer Profile page is available from public navigation and the My Orders page.

The page allows customers to manage:

### Personal details

- Name.
- Age.
- Sex.
- Verified email, read-only.
- Verified phone number, read-only.
- Favorite dishes.
- Dietary preferences.
- Allergy notes.
- Communication preferences.

### Saved addresses

- Address label, such as Home or Work.
- House/flat number.
- Street.
- Area.
- City.
- PIN code.
- Landmark.
- Delivery instructions.
- Default-address flag.
- Edit.
- Delete.

The profile and address API is restricted to the authenticated current user.

Address updates:

- Create a new address.
- Update an existing address owned by the customer.
- Select a default address.
- Automatically assign the first address as default.
- Move default status to another address when the old default is deleted.
- Reject attempts to edit or delete another customer's address.

### Favorite dishes

Favorite dishes are stored as a normalized list.

Duplicate names are removed.

The public menu loads the customer's favorite list.

Dish names matching favorites display a `Recommended for you` label.

This is currently a direct customer-preference recommendation:

- It is not an ML recommendation.
- It is not based on purchase history.
- It does not infer tastes from order combinations.
- It only matches saved customer dish names to currently available menu dishes.

### Allergy matching

Customers enter allergy notes as free text.

The backend:

- Separates comma and semicolon terms.
- Normalizes terms to lowercase.
- Checks dish name and description.
- Checks the dish's active SOP recipe ingredients.
- Returns dish-specific matching terms.

The menu page places a small red `Allergy match` message on matching dish cards.

This is a reminder only.

It does not verify cross-contamination, shared equipment, kitchen handling or allergy-safe status.

---

## 6. Public customer data flow

1. Customer signs up.
2. Email or SMS OTP is sent.
3. OTP is verified.
4. Duplicate username/email/mobile checks are enforced.
5. Customer user is created with the customer role.
6. Customer profile is created automatically when profile data is read or written.
7. Customer manages profile and saved addresses.
8. Customer opens a public menu.
9. Menu JavaScript loads live dish and price data.
10. Menu JavaScript loads favorite dishes and allergy warnings.
11. Customer adds dishes to browser cart.
12. Checkout loads current menu prices, GST and configured fees.
13. Checkout preloads default saved address for a logged-in customer.
14. Customer reviews and submits order.
15. Backend rechecks menu, dish availability and price requirements.
16. Backend creates order and order items.
17. Backend stores customer name, phone and address.
18. Order appears in the admin Orders queue.
19. Order appears in the Sales ledger.
20. Customer sees it in My Orders.

---

## 7. Orders

## 7.1 Menu service

The admin opens a daily service through Orders.

Admin selects:

- Dishes.
- Unit prices.
- Meal service.
- Optional service date.

An open menu status is `published`.

Only dishes with saved SOP recipes can be selected.

The menu reflects immediately on:

- Customer menu.
- Checkout.
- Admin Orders dish selector.
- Admin Prices page.

Existing order line prices remain captured at order creation.

Changing a future menu price does not rewrite previous order-item unit prices.

## 7.2 Admin order capture

The admin can:

- Select a dish.
- Adjust quantity.
- Set a walk-in customer name.
- Enter notes.
- Add items to a draft.
- Create one multi-item order.

The order form supports quantity minus/plus controls.

Draft orders display immediately in the Service overview.

Submitting the form creates an atomic order and order items.

## 7.3 Public and guest orders

Public orders require:

- Active published menu.
- Customer name.
- Valid mobile number.
- At least one item.
- Policy acceptance.
- At least one positive configured price per item.
- Delivery address, when provided.

Public order submission is rate-limited.

Production/staging public ordering is disabled by default. It requires `PUBLIC_ORDERING_ENABLED=true`, an enabled persisted admin setting, and manual payment/order-confirmation modes before the API and checkout settings report it as enabled.

Public order data includes:

- Customer name.
- Customer phone.
- Notes.
- Delivery address.
- Line items.
- Quantities.
- Captured unit prices.

## 7.4 Order list

Admin Orders shows:

- Customer name.
- Phone.
- Delivery address.
- Dish name.
- Quantity.
- Unit price.
- Order total including GST.
- Confirmation status.
- Order status.
- Refund status and refund reason.
- Confirm-order action.
- Refund administration action.

The list refreshes periodically.

---

## 8. Order confirmation workflow

## 8.1 Initial state

New orders begin with:

- `status = placed`.
- `confirmation_status = pending`.
- `payment_status = unpaid` unless changed by an admin.
- `refund_status = none`.

## 8.2 Customer-facing state

The customer My Orders page shows:

- Order ID.
- Placement timestamp.
- Item summary.
- Confirmation status.
- Order status.
- Payment status.
- Refund status.
- Available cancellation/refund actions.

## 8.3 Admin confirmation

Admin can confirm an order that is not cancelled.

Confirming the order sets:

- `status = confirmed`.
- `confirmation_status = confirmed`.
- `confirmed_at` timestamp.

The state is persisted in the order record and returned in:

- Admin Orders.
- My Orders.
- Sales ledger.
- Service-order API.

---

## 9. Cancellation workflow

## 9.1 Customer cancellation

Customers can cancel an order when:

- Order status is `placed`.
- Order status is `confirmed`.

Customers provide an optional cancellation reason.

Cancellation sets:

- `status = cancelled`.
- `confirmation_status = cancelled`.
- `cancelled_at`.
- `cancellation_reason`.

## 9.2 Paid cancelled order

If a cancelled order has `payment_status = paid`, cancellation automatically creates:

- `refund_status = requested`.
- Refund reason.
- Refund request timestamp.
- Refund amount based on subtotal, GST and delivery fee.

The customer sees the refund request in My Orders.

The admin sees the refund request in Orders and Sales.

## 9.3 Unpaid cancelled order

If a cancelled order is unpaid, no payment refund is created.

The order status becomes cancelled and appears in Sales as `CANCELLED`.

## 9.4 Restrictions

Customers cannot cancel:

- Completed service orders.
- Orders already outside the placed/confirmed state.
- Already cancelled orders.

Paid orders generally require refund handling rather than direct cancellation without a refund request.

---

## 10. Refund workflow

## 10.1 Customer refund application

Customers can apply for a refund when:

- The order payment status is `paid`.
- The refund is not already approved, processed or rejected.

The customer provides an optional refund reason.

The request sets:

- `refund_status = requested`.
- Refund reason.
- Refund request timestamp.
- Refund amount based on subtotal, GST and delivery fee.

The customer receives an on-page success status.

## 10.2 Admin refund administration

The Admin Orders page shows refund requests.

Admin actions:

- Mark refund refunded/processed.
- Reject refund.

Marking a refund processed sets:

- `refund_status = processed`.
- `payment_status = refunded`.

Rejecting a refund sets:

- `refund_status = rejected`.

The refund reason can be updated by admin.

## 10.3 Refund status meaning

Refund statuses:

- `none`: no refund request.
- `requested`: customer or system refund request awaiting review.
- `approved`: approved, if used by API state.
- `processed`: refund marked complete.
- `rejected`: refund rejected.

The current Sales status label maps:

- `CANCELLED` for cancelled orders.
- `REFUNDED` for processed refunds.
- `REFUND` for requested or approved refunds.
- `PAID` for paid orders with no active refund.
- `UNPAID` for unpaid orders.

The workflow does not currently call a payment gateway.

---

## 11. Sales ledger

The admin Sales page is at `/pages/sales.html`.

It is linked in every admin sidebar where Sales should be available.

The backend endpoint is `/api/orders/sales/ledger`.

## 11.1 Summary cards

The page displays:

- Order count.
- Gross sales.
- Refund amount.
- Net sales.

When a date filter is selected:

- Cards calculate from filtered orders.
- Day totals filter to that date.
- CSV export filters to that date.

## 11.2 Day-wise totals

For every order date, the page shows:

- Date.
- Order count.
- Gross sales.
- Refund amount.
- Net sales.

Cancelled unpaid orders contribute no sales.

Refunded/processed orders have their refund amount deducted from net sales.

## 11.3 Complete order log

Each order row includes:

- Order ID.
- Timestamp.
- Customer name.
- Customer phone.
- Delivery address.
- Items.
- Quantity.
- Dish name.
- Unit price.
- Subtotal.
- GST.
- Delivery fee.
- Gross total.
- Sales status.
- Payment status.
- Payment reference.
- Refund status.
- Refund amount.
- Order status.
- Confirmation status.
- Cancellation reason.
- Refund reason.

## 11.4 Sales status

The status is derived as follows:

1. Cancelled -> `CANCELLED`.
2. Refund processed -> `REFUNDED`.
3. Refund requested or approved -> `REFUND`.
4. Payment status paid -> `PAID`.
5. Otherwise -> `UNPAID`.

## 11.5 CSV export

CSV export includes:

- Order ID.
- Timestamp.
- Customer.
- Phone.
- Address.
- Item summary.
- Subtotal.
- GST.
- Delivery fee.
- Gross total.
- Net total.
- Sales status.
- Payment status.
- Refund status.
- Order status.
- Confirmation status.

---

## 12. Inventory

The inventory page allows:

- Viewing stock.
- Viewing stock batches.
- Recording purchases.
- Adjusting inventory.
- Viewing current stock and reorder thresholds.
- Viewing stock movements and audit activity.

Inventory operations use backend inventory movements and stock ledgers.

The inventory data flow:

1. Purchase or adjustment is submitted.
2. Backend validates quantity and ingredient.
3. Inventory stock changes.
4. Inventory movement is recorded.
5. Audit log entry is written where applicable.
6. Admin UI reloads live stock.

---

## 13. SOP and dishes

The SOP page manages:

- Dish creation.
- Dish update.
- Dish code.
- Dish name.
- Description.
- Menu label.
- Dish image.
- Combo dishes.
- Combo components.
- Ingredient recipe quantities.
- Recipe versions.

Dish detail:

- A dish must be active to be used.
- Dish codes and names are unique.
- Combo dishes expand their component dishes.
- SOP quantities expand into ingredient requirements.

The latest recipe version is used for kitchen calculations.

Allergy matching also reads recipe ingredients.

---

## 14. Production

The Production page manages daily kitchen batch operations.

Production behavior includes:

- Open menu service.
- Lock service.
- Aggregate SOP requirements.
- Create production batches.
- Allocate inventory.
- Detect shortages.
- Prevent negative stock.
- Record allocations.
- Idempotent service lock.
- Batch status transitions.

Locking a service:

1. Validates the menu.
2. Locks all orders for that service.
3. Aggregates ingredient requirements.
4. Creates production batches.
5. Allocates inventory.
6. Records shortages.
7. Persists saved forecast recommendations where applicable.

A service cannot be unlocked until the backend state permits it.

---

## 15. Chef Log

The Chef Log page records measured post-production data.

It can capture:

- Actual yield.
- Measured ingredient use.
- Waste.
- Shortage.
- Return.
- Remarks.

Chef Log data is used for:

- Reconciliation.
- EOD costing.
- Forecast validation.
- Yield variance.
- Waste analysis.

Chef Log values are preferred over theoretical SOP values when available.

---

## 16. Reconciliation

Reconciliation compares:

- Measured Chef Log quantities.
- Theoretical SOP quantities.
- Allocated production quantities.
- Yield.
- Waste.
- Returned stock.
- Variance.

The reconciliation state is shown on:

- Dashboard.
- Reconciliation page.
- EOD readiness.

---

## 17. Dashboard

The Dashboard shows:

- Today's active menu.
- Total order quantities.
- Production status.
- Chef Log status.
- Reconciliation status.
- Stock shortages.
- Ingredient pull list.
- Theoretical quantity.
- Predicted quantity.
- Available quantity.
- Shortage quantity.
- EOD readiness.
- Generate EOD action.

The Dashboard data is based on the latest menu or explicitly requested daily menu.

If no menu exists:

- It returns a pending closed-state summary.
- It does not fabricate service quantities.

---

## 18. Reports

The Reports page contains:

- Daily summary.
- Weekly report.
- Forecast.
- Purchase recommendations.
- Forecast validation.
- Tamil Nadu mandi prices.
- Mandi price refresh action.

## 18.1 Purchase recommendations

Purchase recommendations come only from live inventory.

For low-stock ingredients, the backend calculates:

- Current stock.
- Reorder threshold.
- Recommended order quantity.

The formula is:

`max(0, reorder_threshold - current_stock + 50% of reorder_threshold)`

This is an inventory purchase recommendation, not a customer dish recommendation.

## 18.2 Forecast recommendations

Service-lock forecast recommendations:

- Use the SOP/recipe baseline.
- Add historical learning only when enough valid data exists.
- Use persisted service-lock recommendations.
- Compare them against later measured Chef Log actuals.

Missing data is not fabricated.

## 18.3 EOD

EOD costing:

- Uses measured Chef Log ingredient quantities where available.
- Falls back to SOP/order estimates for missing measurements.
- Uses persisted dated mandi prices.
- Suppresses profit/loss if data is incomplete.
- Excludes GST from rough profitability.
- Excludes labour, gas, rent, packaging and other overheads where not recorded.

## 18.4 Mandi prices

The system supports:

- Dharun Mandi primary provider.
- Optional data.gov.in fallback.
- ₹/quintal to ₹/kg conversion.
- Persisted snapshots.
- Reporting date display.
- Cached fallback when refresh fails.

---

## 19. Notifications

The notification system supports:

- Notification list.
- Unread/read state.
- Mark all read.
- Mark individual notifications read.
- Admin bell.
- Public notification API for authorized users.
- Polling at a regular interval.

Notifications are used for operational events and workflow updates.

Payment integration is not a source of real transaction notifications yet.

---

## 20. Policies

The admin Policies page supports:

- Privacy policy.
- Cancellation policy.
- Refund policy.
- Allergy and food-safety policy.
- Service/delivery policy.
- Terms and conditions.
- Text policy editor.
- PDF policy upload.
- Published/unpublished state.
- Saved policy list.

Policy content is owner-controlled.

The public policy page reads published policies.

Production checkout policy acceptance is enforced at order submission.

---

## 21. Prices and settings

## 21.1 Prices

The admin Prices page manages:

- GST rate.
- Delivery fee.
- Packaging fee.
- Service fee.
- Individual dish prices.

Dish price changes affect future active menu selection and menu updates where implemented.

Existing order line prices remain unchanged.

## 21.2 Settings

Settings include:

- Timezone.
- Service cutoff.
- Business phone.
- Business email.
- Payment mode.
- Confirmation mode.
- Production domain.
- Hosting region.
- Expense categories.
- Public-order enablement.
- Role permissions.

Production/staging settings require deployable environment configuration.

---

## 22. Stock Master

The admin Stock Master page manages:

- Ingredient master data.
- Mandi commodity alias matching.
- Active status.
- Exact commodity names.

It supports dish and market-price matching.

---

## 23. Audit and security

The backend logs:

- Login.
- Signup.
- User provisioning.
- Order creation.
- Order modification.
- Confirmation.
- Cancellation.
- Refund updates.
- Inventory movements.
- Operational changes.
- Admin settings changes.

Security protections include:

- Password hashing.
- OTP hashing.
- Session cookie.
- CSRF protection.
- Secure cookie configuration for deployable environments.
- Rate limiting.
- RBAC.
- CSP.
- Frame denial.
- MIME-sniffing protection.
- Referrer policy.
- Permissions policy.
- Cross-origin opener policy.
- Sensitive error fallback.
- Request IDs.
- Monitoring hooks.

Public menu and static assets remain public.

Protected admin APIs require a valid session or bearer token and permission.

---

## 24. Database migrations

Alembic migrations implement:

- Initial schema.
- Inventory ledger.
- Production lock idempotency.
- Reporting.
- Market prices.
- AI learning.
- Guest order contact data.
- Dish images.
- Menu pricing.
- Contact enquiries.
- Email OTP challenges.
- Persistent business settings.
- Policy documents.
- Order payment/delivery fields.
- Customer profiles.
- Saved customer addresses.
- Refund request fields.
- Confirmed-at timestamp.

The application does not auto-migrate staging or production.

Migrations must be run explicitly before startup verification.

---

## 25. Validation and test coverage

Backend coverage includes:

- Authentication.
- Login.
- OTP.
- Customer signup.
- Profile and address behavior.
- Duplicate customer identifiers.
- RBAC.
- Cookie and CSRF.
- Menu operations.
- Order creation.
- Public order validation.
- Order locking.
- Stock allocation.
- Idempotent allocation.
- Shortage handling.
- Chef Log.
- Reconciliation.
- EOD.
- Forecast validation.
- Mandi pricing.
- Purchase recommendations.
- Refund/cancellation state.
- Settings.
- Policies.
- Contact.
- Notifications.
- Security headers.
- Health and readiness.
- Backup and restore guards.
- Production configuration guards.

The latest complete backend suite count is 100 passing tests.

The frontend JavaScript was syntax checked with `node --check`.

The public and admin routes were served with HTTP 200 in local verification.

The live customer/admin menu-order flow was verified end to end.

The QA data used for live synchronization verification was removed.

---

## 26. Implemented feature status summary

## Implemented

- Public pages.
- Public menu.
- Browser cart.
- Checkout.
- GST.
- Public order submission.
- Customer/guest order synchronization.
- Admin order queue.
- Admin order confirmation.
- Customer cancellation.
- Paid cancellation refund request.
- Customer refund application.
- Admin refund rejection/processing.
- Professional printable order receipts/invoices using captured order pricing, tax, and fee values.
- Transactional order email/SMS outbox with exponential-backoff retries and in-app order notifications.
- Independent customer email/SMS opt-ins honored when order outbox messages are created.
- Admin-only, paginated order-notification inspection with masked recipients, audit-logged retry of exhausted messages, and duplicate-delivery warning.
- Admin email alerts for new support tickets, with provider failure reporting and in-app fallback alerts.
- Rate-limited, generic-response password recovery using expiring one-time hashed tokens and session revocation.
- Administrator TOTP MFA with encrypted secrets, one-use scoped challenges, replay protection, and one-time recovery codes.
- Correct `0%` GST handling in checkout, order/refund calculations, and invoices.
- Customer password change, email/phone re-verification, account data export, and permanent account deletion with historical order anonymization.
- Customer support tickets with private image attachments, customer/admin replies, staff in-app alerts, paginated admin queue, resolution, and feedback-gated closure.
- Sales ledger.
- Day-wise sales totals.
- Sales status labels.
- CSV export.
- Customer unique account identifiers.
- Email OTP.
- SMS OTP foundation.
- Customer profile.
- Age and sex.
- Name.
- Verified email and phone.
- Favorite dishes.
- Dietary preferences.
- Allergy notes.
- Communication preferences.
- Email and SMS order status notification preferences.
- Saved addresses.
- Default address at checkout.
- Allergy dish warnings.
- Favorite dish `Recommended for you` menu labels.
- Admin inventory.
- SOP.
- Production.
- Chef Log.
- Reconciliation.
- Forecasting.
- Ingredient purchase recommendations.
- Mandi prices.
- Reports.
- Policies.
- Notifications.
- Audit.
- CSRF and session security.

## Not implemented or not payment-integrated

- Real payment gateway.
- Card/UPI payment charge.
- Real payment settlement.
- Payment success/failure webhooks.
- Refund transfer to the original payment method.
- Payment reconciliation with gateway statements.
- Tax invoice/payment invoice integration.
- Payment refund provider API.

## Not yet production-verified

- Production domain and DNS.
- Production TLS.
- Production PostgreSQL live deployment.
- Live TLS Redis.
- Live SMTP domain sending if not previously verified.
- Live Twilio delivery.
- Production payment provider accounts.
- Cloud backup scheduling.
- Cloud mandi refresh scheduling.
- Monitoring webhook delivery.
- Multi-server Redis/session behavior.
- Reverse proxy/CORS/CSP deployment validation.
- Full cross-browser/mobile/payment QA.

---

## 27. Recommendations vs preferences

There are three different recommendation concepts in the system.

### Customer dish recommendations

Direct favorite-dish matching is implemented.

Favorite dish names are matched against the active menu and labeled `Recommended for you`.

No purchase-history ML recommendation is implemented for customers.

### Kitchen purchase recommendations

Implemented from live inventory and reorder thresholds.

Shown on Reports.

### Ingredient/service forecast recommendations

Implemented from SOP baseline and optional learned corrections.

Saved at service lock and compared with measured Chef Log actuals.

---

## 28. Pending production items

The following are outstanding or require owner configuration/production verification:

1. Provision production hosting, DNS/TLS, PostgreSQL, Redis over TLS, deployment secrets, and a staging environment.
2. Apply and rehearse migrations, deployment rollback, backup restore, and readiness checks on staging.
3. Configure and verify SMTP/Twilio, monitoring delivery, cloud mandi refresh, notification retry, and cloud backup schedules; enroll all production admins in MFA.
4. Complete live provider, order/refund, attachment, account export/deletion, browser/mobile, accessibility, load, and security testing.
5. Decide whether delivery-zone/provider integration, delivery tracking, customer purchase-history recommendations, order editing, automatic model retraining, and data-retention automation are required for launch.
6. Supply business-approved prices, fees, manual payment/confirmation procedures, invoice address/tax details, and customer policies.

The payment gateway and real refund transfer remain out of scope. See [LAUNCH_READINESS.md](./LAUNCH_READINESS.md) for the current release checklist and [DEPLOYMENT.md](./DEPLOYMENT.md) for setup steps.
