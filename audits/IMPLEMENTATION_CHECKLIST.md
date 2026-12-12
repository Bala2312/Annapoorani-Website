# Annapoorani Website - Implementation Checklist

> **Historical redesign checklist:** This tracks an earlier UI redesign pass; it is not a complete or current production checklist. See [current implementation](../IMPLEMENTATION.md) and [launch readiness](../LAUNCH_READINESS.md).

## Phase 1: Audit Complete
✅ Read CLAUDE_ARTIFACT.md completely
✅ Audited current frontend structure (HTML, CSS, JS)
✅ Reviewed existing backend structure
✅ Examined reference screenshots and food images

## Phase 2: Establish Shared Design System
- [x] Define color variables in :root (already partially done in style.css)
- [x] Define typography system (serif/sans-serif)
- [x] Define spacing scale
- [x] Define border radius standards
- [x] Define button variants (primary, secondary, ghost, danger, success)
- [x] Define input/select/styles
- [x] Define table styles
- [x] Define card/panel styles
- [x] Define badge/status styles
- [x] Define alert styles
- [x] Define loading/empty states
- [x] Define toast styles
- [x] Define notification panel styles
- [x] Define sidebar/topbar styles
- [x] Define nav-link styles
- [x] Define user-chip/profile-pill styles

## Phase 3: Apply Shared Shell
- [x] Ensure logo appears on all pages (already present)
- [x] Ensure brand name "Sri Annapoorani" and slogan "Taste of Home in Every Bite" consistent
- [x] Verify stable header/navigation/user-area/notification bell
- [x] Ensure sidebar/navigation doesn't jump between pages

## Phase 4: Redesign ADMIN Command Center and Modules
- [x] Dashboard: Premium operational overview with existing backend data
- [x] SOP: Dish creation/editing with combo functionality
- [x] Inventory: Professional ingredient table with stock alerts
- [x] Orders: Clear dish selection, quantity, Add to order, Service Overview
- [x] Production: Planned/actual production tracking
- [x] Chef Log: Chef entries with observations/extra production/notes
- [x] Reconciliation: Preserve business logic, improve presentation
- [x] Reports: Preserve reporting logic, improve presentation
- [x] Settings: Professional interface with ADMIN-only Stock Master
- [x] Stock Master: ADMIN only, accessible through Settings → Stock Master

## Phase 5: Refine Public Experience
- [x] Homepage: Editorial hero section with premium food photography
- [x] About Page: Visually ready with blank content area
- [x] Menu/Order Page: Exactly four sample dishes (IDLI, DOSA, PONGAL, PAROTTA) with correct local images
- [x] Contact Page: Basic contact form

## Phase 6: Integrate Food Images
- [x] Map IDLI → IDLI image
- [x] Map DOSA → DOSA image
- [x] Map PONGAL → PONGAL image
- [x] Map PAROTTA → PAROTTA image
- [x] Use elegant image presentation (consistent aspect ratio, clean cropping)

## Phase 7: Fix Current Regressions
- [x] SOP Fix: Fix "(data:ingredientId || '').replace is not a function" error
- [x] Orders Fix: Ensure dish control usable, Add to order works, Service Overview updates immediately
- [x] Notifications Fix: Bell works, no 404, empty state returns successfully

## Phase 8: Final Verification
- [x] Start backend and frontend
- [x] Hard refresh browser
- [x] Verify branding (logo, brand, slogan on all pages)
- [x] Verify public site (premium home, menu with 4 dishes, correct images, About ready)
- [x] Verify admin experience (login, command center, all modules, Stock Master ADMIN-only)
- [x] Verify SOP functionality (create/edit works, ingredient rows, combo checkbox)
- [x] Verify Orders functionality (selection/input works, Add to order works, Service Overview updates)
- [x] Verify Production, Chef Log, Reconciliation, Reports workflows
- [x] Verify notifications (bell works, no errors, empty state)
- [x] Verify AI functionality remains
- [x] Check console for new JS errors
- [x] Run backend test suite

## Design System Details to Implement
### Colors
- Primary Green: #173f34 (deep forest kitchen green)
- Primary Green Deep: #0d2c26
- Primary Green Soft: #2e594d
- Gold: #d7b560 (muted olive/gold)
- Gold Soft: #f6e7b8
- Cream: #f5f0e8 (warm ivory/cream background)
- Cream Strong: #efe5d2
- Surface: #fffdfb
- Surface Alt: #f7f3ee
- Text Primary: #1e2d29 (dark charcoal)
- Text Secondary: #64716a
- Border: rgba(23, 63, 52, 0.12)
- Success: #2e7a5d
- Warning: #b7782d
- Danger: #b64d3b
- Shadow: 0 20px 45px rgba(10, 29, 25, 0.08)
- Shadow Soft: 0 8px 22px rgba(11, 24, 21, 0.06)

### Typography
- Serif: Playfair Display (headings, titles)
- Sans: Inter (body, navigation, forms, buttons, tables)

### Spacing & Radius
- Border Radius: 12px (standard), 20px (cards/panels), 999px (pills/badge)
- Button padding: 0.72rem 1.1rem
- Input min-height: 48px
- Table cell padding: 0.8rem 0.75rem
- Card padding: 1.25rem
- Stat card min-height: 150px

### Components
- Buttons: Primary (green gradient), Secondary (transparent with green border), Ghost (transparent), Danger (red gradient)
- Form-controls: Refined borders, focus states
- Checkbox: ~18px with animated tick
- Tables: Premium but operational, readable data, subtle hover
- Cards: Subtle shadows, refined borders
- Toast: Slide-in animation, colored borders by type
- Notification Panel: Fixed position, fade-in transform

## Files to Work On
### HTML Files
- frontend/index.html (public homepage)
- frontend/about.html
- frontend/menu.html
- frontend/contact.html
- frontend/pages/dashboard.html
- frontend/pages/sop.html
- frontend/pages/inventory.html
- frontend/pages/orders.html
- frontend/pages/production.html
- frontend/pages/chef-log.html
- frontend/pages/reconciliation.html
- frontend/pages/reports.html
- frontend/pages/settings.html
- frontend/pages/stock-master.html

### CSS Files
- frontend/css/style.css (main stylesheet)

### JS Files (only modify when necessary for UI/functionality)
- frontend/js/api.js
- frontend/js/auth.js
- frontend/js/components.js
- frontend/js/dashboard.js
- frontend/js/orders.js
- frontend/js/sop.js
- frontend/js/settings.js
- frontend/js/notifications.js
- frontend/js/production.js
- frontend/js/reconciliation.js
- frontend/js/stock-master.js

## Verification Points
- Logo on every page
- Brand name and slogan consistent
- Responsive design (desktop/laptop/tablet)
- No horizontal overflow
- No broken tables or overlapping cards
- All existing functionality preserved
- Backend architecture unchanged
- Database not altered