# Cloud Kitchen Inventory & AI Management System

> **Reference artifact:** This is an earlier architecture/design proposal, not the current implementation record. For implemented behavior and production gates, use [IMPLEMENTATION.md](./IMPLEMENTATION.md), [LAUNCH_READINESS.md](./LAUNCH_READINESS.md), and [DEPLOYMENT.md](./DEPLOYMENT.md).

### Architecture & Design Diagrams — v2, single outlet

Field names and types are indicative — adjust to whatever stack you build in.

Standalone build — no Positeasy/POS integration (no API access), so this owns its data model end to end from day one.

---

## 0. Final End-to-End Workflow

```mermaid
flowchart TD
    Zero[Phase 0: start manual yield and waste logging now, before any code]
    Zero --> Menu[Daily Menu Setup for this service]
    Menu --> OrderP[Order Placement until cutoff time]
    OrderP --> Calc[Raw Material Calculation: combo to dish to ingredient via SOP]
    Calc --> Alloc[Stock Allocation - deducted immediately]
    Alloc --> Cook[Cooking - offline]
    Cook --> Yield[Chef Log: Yield + Remarks Entry]
    Yield --> Waste[Waste decomposed into ingredients via SOP ratios]
    Waste --> Log[Logged as training data; incremental model nudge]
    Log --> Recon[Per-Service Reconciliation - automatic]
    Recon --> More{More services today?}
    More -->|Yes, next service| Menu
    More -->|No, day done| EOD[End-of-Day Summary - manager taps button]
    EOD --> WeekCheck{End of week?}
    WeekCheck -->|No| Menu
    WeekCheck -->|Yes| Forecast[Weekly Forecast + Model Health Check]
    Forecast --> Buy[Procurement buys per recommendation]
    Buy --> Purchase[Bulk Purchase Entry - stock updated]
    Purchase --> Menu
```

Notes on this final pass:

- **Model complexity is staged, not fixed.** With one outlet, a popular dish gets maybe 200-300 data points a year — not enough for LSTM/deep learning to generalize. Start both models (Demand Forecasting, Yield Prediction — just these two, not four) as simple statistical methods: moving average with day-of-week adjustment. They plug into the same incremental-update pipeline from day one, so swapping in real ML once you have months of clean history is a model swap, not a redesign.
- **Market price signal = Agmarknet**, the Government of India's free daily mandi price feed (data.gov.in), district-level, min/max/modal per commodity. It's wholesale ₹/quintal, not your supplier's invoice price — use it as a directional signal ("tomato's up, buy today"), not as an exact cost figure.
- **Chatbot is last, and optional.** For one kitchen's daily volume, a well-built form beats typing a sentence at the model. Build it only once the core loop is running and the yield-entry habit has stuck.
- **The one thing that has to happen before anything else:** the yield + remarks entry has to actually get used, every service, by a tired chef on a busy day. If that habit doesn't hold, no model downstream matters. Everything above this line is why the app exists. Everything below is optimization on top of it.

---

## 0.1 Actors & Use Cases

```mermaid
flowchart LR
    subgraph Actors[ ]
        direction TB
        Chef((Chef))
        Staff((Staff / Manager))
        Proc((Procurement))
        Sched((Scheduler))
    end

    subgraph System[Cloud Kitchen System]
        UC1([Define SOP])
        UC2([Set Daily Menu])
        UC3([Place Orders])
        UC4([View Dashboard / Pull List])
        UC5([Enter Chef Log: Yield + Remarks])
        UC6([Generate End-of-Day Summary])
        UC7([Enter Bulk Purchase])
        UC8([View Inventory])
        UC9([View Forecast])
        UC10([Run Weekly Forecast and Retrain])
        UC11([Receive Alerts])
        UC12([Chat: Log or Ask])
    end

    Chef --> UC1
    Chef --> UC4
    Chef --> UC5
    Chef --> UC12
    Staff --> UC2
    Staff --> UC3
    Staff --> UC4
    Staff --> UC6
    Staff --> UC9
    Staff --> UC11
    Proc --> UC7
    Proc --> UC8
    Proc --> UC9
    Sched --> UC10
    UC10 --> UC9
```

---

## 1. Design Notes

Versus the original draft, and refined through this session:

- **Modular monolith, not 8 microservices.** Same logical modules, one deployable app — cleaner to build for a single outlet, with clean boundaries to split later.
- **One Postgres DB, not three. No Kafka.** Your flows are request/response plus scheduled jobs, not a real-time event stream.
- **Added:** Procurement flow, Notifications, Audit log.
- **Daily Menu Setup per service.** Staff pick what's on offer (and what's inside a combo like "full meals") fresh before each breakfast/lunch/dinner — not a fixed global template.
- **Combo dishes are a bill of materials.** A dish can be made of other dishes (self-referencing structure), so a combo expands into component dishes, which expand into ingredients via SOP.
- **Yield entries now carry remarks.** ("400ml sambhar wasted") which the system decomposes into ingredient-level waste using the same SOP ratios used for allocation.
- **Per-service reconciliation is automatic; the day-level summary is button-triggered** once the last service's remarks are in.
- **Two-tier AI learning** — incremental update after every meal service, plus a weekly full evaluation/retrain safety net (see Section 2).
- **Chatbot does both** — structured data logging and answering questions.

---

## 2. AI Learning Strategy

"Update after every meal service" and "check performance at week end" aren't in conflict — they're two tiers of the same system:

- **Incremental update, every service.** Each time a yield/remarks entry is logged, the Demand Forecasting and Yield Prediction models take a small fine-tuning step on that one data point — fast, cheap, keeps them current with today's reality.
- **Weekly full evaluation.** Incremental-only updates can drift over time — a model that only ever nudges itself can wander from ground truth. Once a week, the AI Service evaluates itself against the full accumulated history; if accuracy has slipped past a threshold, it does a full retrain from scratch on all the data rather than another small nudge.

This gives same-day responsiveness without the model slowly going stale — standard practice for this kind of online-learning setup.

**On "make as many models as needed":** the architecture supports that directly — the AI Service (Section 3) is a pluggable slot, not a hardcoded pair. Starting with two isn't a ceiling, it's what year-one data can actually train well. The moment a specific problem shows up that a third model would genuinely solve — a wastage-hotspot classifier, a supplier-reliability score, whatever the logs point to — it slots into the same incremental-update pipeline the same way. Five undertrained models on thin data won't be "best"; two well-trained ones that earn a third when the data justifies it will.

---

## 3. System Architecture

```mermaid
flowchart TB
    subgraph Clients
        UI[Web and Mobile UI<br/>Staff / Chef / Manager / Procurement]
        Chat[GenAI Chat Widget]
    end

    GW[API Layer / BFF]

    subgraph Core[Core Application - Modular Monolith]
        Auth[Auth and Users]
        Proc[Procurement]
        Inv[Inventory and Stock]
        Menu[Menu and SOP]
        Ord[Order Management]
        Prod[Production and Yield]
        Analytics[Analytics and Reporting]
        Notif[Notifications]
        Audit[Audit Log]
    end

    subgraph AI[AI Service]
        Demand[Demand Forecasting Model]
        YieldM[Yield Prediction Model]
        Monitor[Weekly Eval and Retrain]
    end

    LLM[GenAI Chatbot Service<br/>LLM + Function Calling + Q and A]
    Cron[Scheduler<br/>Weekly forecast / weekly eval]
    DB[(PostgreSQL)]
    Cache[(Redis - optional)]
    Ext[External Market Price API]

    UI --> GW
    Chat --> LLM --> GW
    GW --> Core
    Prod -.->|incremental update per service| AI
    Cron --> Analytics
    Cron --> AI
    Core --> DB
    AI --> DB
    Analytics --> Ext
    Analytics --> Cache
    Analytics --> Notif
```

---

## 4. Domain / Class Model

```mermaid
classDiagram
    class User {
        +int id
        +string name
        +string role
    }
    class Ingredient {
        +int id
        +string name
        +string unit
        +float currentStock
        +float reorderThreshold
    }
    class StockBatch {
        +int id
        +int ingredientId
        +float quantityPurchased
        +float costPerUnit
        +string supplier
        +date purchaseDate
        +string monthTag
    }
    class MarketPrice {
        +int id
        +int ingredientId
        +float price
        +date recordedDate
    }
    class Dish {
        +int id
        +string name
        +bool isCombo
    }
    class DishComponent {
        +int id
        +int parentDishId
        +int componentDishId
        +float quantityPerUnit
    }
    class RecipeSOP {
        +int id
        +int dishId
        +int ingredientId
        +float quantityPerBaseUnit
        +int baseUnitCount
    }
    class DailyMenu {
        +int id
        +date serviceDate
        +string mealService
    }
    class DailyMenuItem {
        +int id
        +int dailyMenuId
        +int dishId
    }
    class Order {
        +int id
        +int dailyMenuId
        +datetime placedAt
        +string status
    }
    class OrderItem {
        +int id
        +int orderId
        +int dishId
        +int quantityOrdered
    }
    class ProductionBatch {
        +int id
        +int dailyMenuId
        +int dishId
        +int plannedQuantity
        +string status
    }
    class StockConsumption {
        +int id
        +int productionBatchId
        +int ingredientId
        +float quantityAllocated
        +float quantityUsed
    }
    class YieldEntry {
        +int id
        +int productionBatchId
        +int actualYield
        +string remarksText
        +datetime enteredAt
    }
    class WasteDecomposition {
        +int id
        +int yieldEntryId
        +int ingredientId
        +float wastedQuantity
    }
    class ServiceReconciliation {
        +int id
        +int dailyMenuId
        +float totalRawMaterialUsed
        +float totalCost
    }
    class DailySummary {
        +int id
        +date serviceDate
        +float totalOrders
        +float totalCost
        +float groceriesUsed
    }
    class ForecastResult {
        +int id
        +int ingredientId
        +string period
        +float predictedDemand
        +float suggestedPurchaseQty
    }
    class ModelUpdateLog {
        +int id
        +string modelName
        +string updateType
        +datetime timestamp
        +float performanceMetric
    }

    Dish "1" --> "*" DishComponent : components
    Dish "1" --> "*" RecipeSOP
    Ingredient "1" --> "*" RecipeSOP
    Ingredient "1" --> "*" StockBatch
    Ingredient "1" --> "*" MarketPrice
    DailyMenu "1" --> "*" DailyMenuItem
    DailyMenuItem "*" --> "1" Dish
    DailyMenu "1" --> "*" Order
    Order "1" --> "*" OrderItem
    OrderItem "*" --> "1" Dish
    DailyMenu "1" --> "*" ProductionBatch
    ProductionBatch "*" --> "1" Dish
    ProductionBatch "1" --> "*" StockConsumption
    StockConsumption "*" --> "1" Ingredient
    ProductionBatch "1" --> "1" YieldEntry
    YieldEntry "1" --> "*" WasteDecomposition
    WasteDecomposition "*" --> "1" Ingredient
    DailyMenu "1" --> "1" ServiceReconciliation
    ForecastResult "*" --> "1" Ingredient
    User "1" --> "*" StockBatch
    User "1" --> "*" Order
```

*(DailySummary rolls up several ServiceReconciliation rows for the same date — a query, not a hard foreign key, so it's left off the diagram for readability.)*

---

## 5. Key Workflows (Sequence Diagrams)

### 5.1 Daily Menu Setup

```mermaid
sequenceDiagram
    actor Mgr as Manager/Chef
    participant UI as Web/Mobile UI
    participant Menu as Menu Module
    participant DB as Database

    Mgr->>UI: Open "Set up today's menu" for a service
    UI->>Menu: getAvailableDishes()
    Menu->>DB: fetch dish catalog and SOPs
    DB-->>Menu: dish list
    Menu-->>UI: show dish picker
    Mgr->>UI: select dishes for today; define combo contents
    UI->>Menu: saveDailyMenu(service, date, items, comboComponents)
    Menu->>DB: insert DailyMenu, DailyMenuItems, DishComponent updates
    Menu-->>UI: menu published
```

### 5.2 Bulk Purchase Entry

```mermaid
sequenceDiagram
    actor P as Procurement Staff
    participant UI as Web/Mobile UI
    participant Proc as Procurement Module
    participant Inv as Inventory Module
    participant DB as Database

    P->>UI: Enter bulk purchase (ingredient, qty, cost, supplier)
    UI->>Proc: createPurchaseEntry()
    Proc->>DB: insert StockBatch record
    Proc->>Inv: updateStock(ingredientId, +qty)
    Inv->>DB: update Ingredient.currentStock
    Inv-->>Proc: stock updated
    Proc-->>UI: "Stock updated"
```

### 5.3 Order Placement → Raw Material Calculation

```mermaid
sequenceDiagram
    actor S as Staff
    participant UI as Web/Mobile UI
    participant Ord as Order Module
    participant Menu as Menu Module
    participant Prod as Production Module
    participant Inv as Inventory Module
    participant DB as Database

    loop until cutoff time
        S->>UI: tap "+" add order line
        UI->>Menu: search dish (autocomplete from today's menu)
        Menu-->>UI: matching dishes
        S->>UI: pick dish and quantity, repeat
    end
    S->>UI: submit orders for the service
    UI->>Ord: createOrders(items[])
    Ord->>DB: save Orders and OrderItems
    Note over Ord,Prod: cutoff time reached
    Ord->>Prod: aggregateOrders(service, date)
    Prod->>Menu: expand combo dishes into component dishes
    Prod->>Menu: get SOP for each component dish
    Prod->>Prod: sum total raw materials needed
    Prod->>Inv: allocateStock(ingredients, quantities)
    Inv->>DB: deduct allocated stock
    Prod->>DB: save ProductionBatch per dish
    Prod-->>UI: "Pull list for this service"
```

### 5.4 Cooking → Yield + Remarks → Waste Decomposition → Incremental Update

```mermaid
sequenceDiagram
    actor C as Chef
    participant UI as Web/Mobile UI
    participant Prod as Production Module
    participant Menu as Menu Module
    participant AI as AI Service
    participant DB as Database

    Note over C: Cooking happens offline

    C->>UI: enter actual yield and remarks
    UI->>Prod: recordYield(productionBatchId, actualQty, remarksText)
    Prod->>Prod: computeVariance(planned, actual)
    Prod->>Menu: get SOP ratios for the dish
    Prod->>Prod: decompose remarks into ingredient-level waste
    Prod->>DB: save YieldEntry and WasteDecomposition
    Prod->>AI: pushDataPoint(variance, waste, context)
    AI->>AI: incremental update (fine-tune on this data point)
    AI->>DB: log ModelUpdateLog (type = INCREMENTAL)
    Prod-->>UI: "Logged"
```

### 5.5 Per-Service Reconciliation (automatic)

```mermaid
sequenceDiagram
    participant Prod as Production Module
    participant Analytics as Analytics Module
    participant Ext as Market Price API
    participant DB as Database
    participant Notif as Notifications

    Note over Prod: last YieldEntry for the service saved
    Prod->>Analytics: serviceComplete(dailyMenuId)
    Analytics->>DB: get all StockConsumption for this service
    Analytics->>Ext: getCurrentMarketPrices(ingredientIds)
    Ext-->>Analytics: current prices
    Analytics->>Analytics: compute raw material used, cost vs market
    Analytics->>DB: save ServiceReconciliation
    alt shortage or waste above threshold
        Analytics->>Notif: alert manager
    end
```

### 5.6 End-of-Day Summary (button-triggered)

```mermaid
sequenceDiagram
    actor Mgr as Manager
    participant UI as Web/Mobile UI
    participant Analytics as Analytics Module
    participant DB as Database

    Note over UI: last service (dinner) reconciled, button enabled
    Mgr->>UI: tap "Generate End-of-Day Summary"
    UI->>Analytics: generateDailySummary(date)
    Analytics->>DB: fetch all ServiceReconciliations for date
    Analytics->>Analytics: roll up orders, raw material used, cost vs market, groceries used
    Analytics->>DB: save DailySummary
    Analytics-->>UI: show day's report
```

### 5.7 Weekly Forecast + Model Health Check

```mermaid
sequenceDiagram
    participant Cron as Scheduler
    participant AI as AI Service
    participant DB as Database
    participant Proc as Procurement Module

    Cron->>AI: triggerWeeklyJob()
    AI->>DB: pull week's ModelUpdateLog and accumulated data
    AI->>AI: evaluate accuracy vs actual outcomes
    alt performance dropped or drift detected
        AI->>AI: full retrain from accumulated history
        AI->>DB: save new model version
    end
    AI->>AI: run Demand Forecasting for next period
    AI->>DB: save ForecastResult
    AI-->>Proc: "Buy this much of X, Y, Z next week/month"
```

### 5.8 GenAI Chatbot (logging + Q&A)

```mermaid
sequenceDiagram
    actor S as Staff
    participant Chat as Chat Widget
    participant LLM as GenAI Chatbot Service
    participant API as API Layer

    S->>Chat: message (log entry OR a question)
    Chat->>LLM: send message
    LLM->>LLM: classify intent
    alt data entry
        LLM->>API: call matching function (e.g. recordExtraUsage)
        API-->>LLM: confirmed
        LLM-->>Chat: "Logged"
    else question
        LLM->>API: query matching read endpoint (e.g. getCurrentStock)
        API-->>LLM: data
        LLM-->>Chat: answer in natural language
    end
    Chat-->>S: response
```

---

## 6. Lifecycles (State Diagrams)

### 6.1 Order Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Placed
    Placed --> IncludedInBatch: cutoff reached, aggregated into a ProductionBatch
    IncludedInBatch --> Fulfilled: service reconciled
    Placed --> Cancelled: cancelled before cutoff
    Cancelled --> [*]
    Fulfilled --> [*]
```

### 6.2 Production Batch Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Planned
    Planned --> Allocated: raw materials calculated, stock deducted
    Allocated --> Cooking
    Cooking --> YieldRecorded: yield and remarks entered
    YieldRecorded --> Reconciled: service reconciliation runs
    Reconciled --> [*]
```

### 6.3 Stock Batch / Ingredient Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Purchased
    Purchased --> InStock: added to inventory
    InStock --> PartiallyAllocated: reserved for production
    PartiallyAllocated --> InStock: unused portion returned
    InStock --> LowStock: below reorder threshold
    LowStock --> ReorderTriggered: alert sent to procurement
    ReorderTriggered --> Purchased: new batch purchased
    InStock --> Depleted: fully consumed
    Depleted --> [*]
```

---

## 7. Suggested Build Order

0. **Phase 0 — Before any code:** Start logging yield and waste by hand (paper or a Google Form) — dish, planned, actual, wasted, every service. Confirm the habit sticks for a month. This is the training data Phase 3 needs, and the cheapest possible test of whether the workflow survives real kitchen chaos.
1. **Phase 1 — Core:** Ingredients, Menu/SOP setup (including combos), Orders, Production & Yield+Remarks entry, per-service reconciliation.
2. **Phase 2 — Day-level reporting:** End-of-day summary button, notifications, audit log, Agmarknet price pull.
3. **Phase 3 — AI v1 (simple methods):** Moving-average/day-of-week forecasting and yield prediction, wired into the incremental-update + weekly-eval pipeline. Two models only — Demand Forecasting and Yield Prediction.
4. **Phase 4 — AI v2 (real ML):** Once several months of clean logged history exist, swap the simple methods for trained models within the same pipeline.
5. **Phase 5 — Optional:** Chatbot (function-calling + Q&A); Market Price Predictor if the Agmarknet signal isn't enough on its own.

---

## 8. Pages & UI Spec

### SOP Page

**Purpose:** define what a dish is made of.

- Add a dish (e.g. "Parotta"), mark whether it's a combo or a base dish.
- **Base dish:** add ingredient rows one at a time — ingredient (pick existing or add new), quantity, unit. E.g. *10 parottas = 400g maida + 30ml oil.*
- **Combo dish** (e.g. "Full Meals"): pick which dishes it's built from and how many of each, instead of ingredients directly — the system resolves ingredients through those dishes' own SOPs.
- Edited SOPs apply going forward; past orders keep the ratios that were live when they were cooked, so historical cost/variance data doesn't shift retroactively.

### Inventory Page

**Purpose:** everything about what's in stock.

- **Log Purchase:** ingredient, quantity, cost, supplier, date — submitting adds straight to current stock.
- **Current Stock view:** every ingredient with quantity on hand, reorder threshold, and a low-stock flag for anything below it.
- **History:** past purchases, filterable by ingredient or date, feeding the monthly stock view you described originally.

### Orders Page

**Purpose:** capture a service's orders and close them out as a named set.

- Meal service is auto-detected from time of day (or picked manually): Breakfast / Lunch / Dinner.
- **+** adds an order line; typing a dish shows autocomplete from today's active menu (set on the Dashboard or here, depending on your preference).
- Once all orders are in, staff confirm the batch — it's saved as a set, e.g. *"Breakfast — 20 Sep 2026,"* and locked at the cutoff time. That triggers raw material calculation behind the scenes.
- **Logs tab:** past order sets, each showing its total items and a link through to that service's reconciliation.

### Dashboard Page

**Purpose:** the operational cockpit — what to cook, right now.

- Header: current date/time and the active service.
- **"To Use" list:** one line per ingredient, quantity calculated from today's locked order set × SOP.
- Each line is checked against current inventory:
  - Enough stock → shown plainly: *"Use 3kg tomato."*
  - Not enough → flagged clearly: *"Need 3kg tomato, only 2kg in stock — 1kg short."* This surfaces the problem before cooking starts, not after.
- Once the service is cooked and logged, the same page can show that service's variance summary.
- **"Generate End-of-Day Summary"** button appears here once the last service's Chef Log is in.

### Chef Log Page

**Purpose:** what actually happened, in the chef's own words.

- Shows the service just cooked and what was planned per dish.
- Chef enters actual yield per dish, and a free-text remark for anything extra or short (*"400ml sambhar wasted," "ran out of curd rice, 5 orders short"*).
- Submitting triggers the variance calculation, ingredient-level waste decomposition, and the incremental model update — all invisible to the chef, who just sees "Logged."

### Reports (rounds out the loop)

Not explicitly in your list, but end-of-day summaries and the weekly forecast need somewhere to live beyond the Dashboard's current view — a simple Reports page (or a "History" tab under Dashboard) holding past End-of-Day Summaries and the weekly forecast/purchase recommendation. Fold it into the Dashboard if you'd rather keep the sidebar shorter.

### Settings (minimal, but needed)

User accounts and roles (who can log purchases vs. who can only view), reorder thresholds, meal-service cutoff times.

---

## 9. Final User Flow & Sidebar

| Sidebar item | What it does | Who uses it |
|---|---|---|
| 🏠 **Dashboard** | Today's service, the "To Use" pull list with stock checks, variance summary, End-of-Day button | Chef, Staff, Manager |
| 📖 **SOP** | Define/edit dish recipes and combos | Manager (occasionally Chef) |
| 📦 **Inventory** | Log bulk purchases, view current stock and history | Procurement |
| 🧾 **Orders** | Enter a service's orders, close the set, view past sets | Staff/Manager |
| 👨‍🍳 **Chef Log** | Log actual yield + remarks after cooking | Chef |
| 📊 **Reports** | Past End-of-Day summaries, weekly forecast, purchase recommendations | Manager, Procurement |
| 💬 **Chat** (Phase 5) | Log entries or ask questions in natural language | Anyone |
| ⚙️ **Settings** | Users/roles, reorder thresholds, cutoff times | Manager |

**A day, screen by screen:**

1. Morning — Manager opens **SOP** only if today's menu needs a new dish or a combo tweak; otherwise skips straight to **Orders**.
2. **Orders** — staff key in breakfast orders as they come in; at cutoff, the set is locked and named.
3. **Dashboard** — the "To Use" list appears automatically; if anything's short, it's flagged here before anyone starts cooking.
4. Kitchen cooks, offline.
5. **Chef Log** — chef logs actual yield and any remarks the moment the pass is done.
6. Back to **Dashboard** — variance shown for that service; process repeats for lunch, then dinner.
7. After dinner's Chef Log entry, the **Dashboard**'s "Generate End-of-Day Summary" button lights up — Manager taps it, sees the day's totals.
8. End of week — **Reports** shows the forecast and purchase recommendation; **Inventory** is where Procurement acts on it, logging the next bulk purchase.
