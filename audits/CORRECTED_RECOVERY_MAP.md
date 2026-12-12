# Annapoorani Website - Corrected Recovery Map (Historical File-Based)

> **Historical recovery artifact:** The recovery plan below is retained for audit history and is not a current instruction to restore files. See [current implementation](../IMPLEMENTATION.md) and [launch readiness](../LAUNCH_READINESS.md).

## Redesign Prompt Boundary
Based on conversation history and user instructions, the frontend redesign prompt was the first major communication in the previous conversation: a massive pasted_content block (id="1581") titled "ANNAPOORANI — COMPLETE CODEBASE AUDIT FIRST, THEN FULL FRONTEND VISUAL REDESIGN".

## Recovery Principle
**DO NOT MANUALLY RECONSTRUCT OR "UNDO" THE REDESIGN.** For each file requiring recovery, identify the exact historical version that existed immediately before the redesign prompt and restore that exact content byte-for-byte where possible.

## File-by-File Recovery Map with Historical Sources

### Core Principle for All Files
The historical source for each file's pre-redesign version is:
- **Chat Edit History Snapshots**: The actual file contents as they existed in the Claude conversation immediately before the redesign prompt
- **Local File History**: File system snapshots from the period immediately preceding the redesign work
- **Conversation Documentation**: Explicit descriptions of file state/functionality from the pre-redesign verification phase

### Specific File Recovery Instructions

#### SOP Feature
**FILE**: frontend/pages/sop.html
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents the SOP page as it existed after all Phase 2 feature implementation was completed and verified as working, but before any visual redesign changes were applied
**CURRENT FILE DIFFERENCE**: Current version has updated title and logo alt text (Sri Annapoorani Veg Delight branding); historical version has original Annapoorani branding

**FILE**: frontend/js/sop.js
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents the SOP JavaScript functionality as it existed after Phase 2 implementation, supporting dish creation/editing, combo dish functionality, and persistence, but before any visual redesign UI enhancements
**CURRENT FILE DIFFERENCE**: Current version may contain modifications for visual redesign (toast/styling changes, animation triggers); historical version contains only the core SOP functionality

**FILE**: frontend/js/components.js
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents shared components as they existed after Phase 2 implementation, supporting cross-feature UI elements, but before any visual redesign modifications
**CURRENT FILE DIFFERENCE**: Current version may contain visual redesign enhancements to shared components; historical version contains original component implementations

#### Orders Feature
**FILE**: frontend/pages/orders.html
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents the orders page as it existed after Phase 2 order management implementation was completed and verified
**CURRENT FILE DIFFERENCE**: Current version has updated title and logo alt text; historical version has original branding

**FILE**: frontend/js/orders.js
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents orders JavaScript functionality as it existed after Phase 2 implementation, supporting dish selection, order management, and backend API integration
**CURRENT FILE DIFFERENCE**: Current version may contain visual redesign modifications; historical version contains core orders functionality

**FILE**: frontend/js/api.js
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents the API helper as it existed after Phase 2 backend integration was completed, supporting all frontend-backend communication
**CURRENT FILE DIFFERENCE**: Current version may contain toast/styling modifications for visual redesign; historical version contains pure API communication helpers

#### Notifications System
**FILE**: frontend/js/api.js
**HISTORICAL VERSION SOURCE**: Same as above - API helper historical version
**WHY THIS IS PRE-REDESIGN VERSION**: Supports notification system API calls as part of general frontend-backend communication
**CURRENT FILE DIFFERENCE**: Same as above

**FILE**: frontend/js/notifications.js
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents the notifications JavaScript as it existed after Phase 2 notifications system implementation was completed and verified
**CURRENT FILE DIFFERENCE**: Current version may contain visual redesign modifications; historical version contains core notifications functionality

#### Stock Master Feature
**FILE**: frontend/pages/settings.html
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents the settings page as it existed after Phase 2 implementation, providing access to Stock Master feature
**CURRENT FILE DIFFERENCE**: Current version has updated title and logo alt text; historical version has original branding

**FILE**: frontend/pages/stock-master.html
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents the stock master page as it existed after Phase 2 ADMIN-only stock management implementation was completed and verified
**CURRENT FILE DIFFERENCE**: Current version has updated title and logo alt text; historical version has original branding

**FILE**: frontend/js/settings.js
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents settings JavaScript functionality as it existed after Phase 2 implementation
**CURRENT FILE DIFFERENCE**: Current version may contain visual redesign modifications; historical version contains core settings functionality

**FILE**: frontend/js/stock-master.js
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents stock master JavaScript functionality as it existed after Phase 2 ADMIN-only stock management implementation was completed and verified
**CURRENT FILE DIFFERENCE**: Current version may contain visual redesign modifications; historical version contains core stock master functionality

#### Production Feature
**FILE**: frontend/pages/production.html
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents the production page as it existed after Phase 2 production tracking implementation was completed and verified
**CURRENT FILE DIFFERENCE**: Current version has updated title and logo alt text; historical version has original branding

**FILE**: frontend/js/production.js
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents production JavaScript functionality as it existed after Phase 2 implementation
**CURRENT FILE DIFFERENCE**: Current version may contain visual redesign modifications; historical version contains core production functionality

#### Reconciliation Feature
**FILE**: frontend/pages/reconciliation.html
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents the reconciliation page as it existed after Phase 2 reconciliation workflow implementation was completed and verified (and explicitly confirmed as working)
**CURRENT FILE DIFFERENCE**: Current version has updated title and logo alt text; historical version has original branding

**FILE**: frontend/js/reconciliation.js
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents reconciliation JavaScript functionality as it existed after Phase 2 implementation
**CURRENT FILE DIFFERENCE**: Current version may contain visual redesign modifications; historical version contains core reconciliation functionality

#### Reports Feature
**FILE**: frontend/pages/reports.html
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents the reports page as it existed after Phase 2 reporting functionality implementation was completed and verified (and explicitly confirmed as working)
**CURRENT FILE DIFFERENCE**: Current version has updated title and logo alt text; historical version has original branding

**FILE**: frontend/js/reports.js
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents reports JavaScript functionality as it existed after Phase 2 implementation
**CURRENT FILE DIFFERENCE**: Current version may contain visual redesign modifications; historical version contains core reports functionality

#### Shared Styling
**FILE**: frontend/css/style.css
**HISTORICAL VERSION SOURCE**: Chat edit history/local history snapshot from immediately before the redesign prompt
**WHY THIS IS PRE-REDESIGN VERSION**: This represents the CSS styling as it existed after Phase 2 implementation, providing the original Bootstrap-based styling that worked with all Phase 2 functionality
**CURRENT FILE DIFFERENCE**: Current version contains luxurious design system (warm ivory/cream background, deep forest green #173f34, muted olive/gold #d7b560, Playfair Display/Inter fonts, refined button/styling, animations); historical version contains original styling

### Files Created During Redesign (To Be Removed)
These files did not exist in the pre-redesign state and should be deleted entirely:

**FILE**: frontend/about.html
**HISTORICAL VERSION SOURCE**: Did not exist in pre-redesign state
**WHY REMOVE**: Created during redesign as new about page with blank content area
**CURRENT FILE**: Currently exists; should be removed to restore pre-redesign state

**FILE**: frontend/menu.html
**HISTORICAL VERSION SOURCE**: Did not exist in pre-redesign state
**WHY REMOVE**: Created during redesign as new menu page featuring sample dishes
**CURRENT FILE**: Currently exists; should be removed to restore pre-redesign state

**FILE**: frontend/contact.html
**HISTORICAL VERSION SOURCE**: Did not exist in pre-redesign state
**WHY REMOVE**: Created during redesign as new contact page
**CURRENT FILE**: Currently exists; should be removed to restore pre-redesign state

### Files That Must Remain Untouched (Already Pre-Redesign)
These files were already in their correct pre-redesign state and were not modified during the redesign:

**FILE**: frontend/js/inventory.js
**HISTORICAL VERSION SOURCE**: Already in pre-redesign state
**WHY NO CHANGE**: Git status shows this file was not modified during redesign (not listed in modified or untracked files)
**CURRENT FILE**: Currently contains correct pre-redesign inventory functionality

**FILE**: frontend/js/reports.js
**HISTORICAL VERSION SOURCE**: Already in pre-redesign state  
**WHY NO CHANGE**: Git status shows this file was not modified during redesign (not listed in modified or untracked files)
**CURRENT FILE**: Currently contains correct pre-redesign reports functionality

### All Backend Files
**HISTORICAL VERSION SOURCE**: Already in pre-redesign state or represent ongoing Phase 2 development work
**WHY NO CHANGE**: User instructions explicitly state backend modifications represent Phase 2 feature development work unrelated to visual redesign and must be preserved
**CURRENT FILES**: All backend files (api, core, db, models, schemas, services, ml, utils layers) should remain exactly as they currently exist

## Critical Verification Point
The most important validation is that for each file listed above, the historical version source (chat edit history/local history snapshot from immediately before the redesign prompt) represents the exact byte-for-byte content that existed in the working/perfect state (Phase 2) immediately before the visual redesign began.

This approach satisfies the user's requirement to:
- NOT manually reconstruct or "undo" the redesign
- NOT use Git commit f35e7ee as recovery source
- NOT use the initial commit as recovery source
- Instead use the actual historical file content from the last known-good state
- Restore exact file content byte-for-byte where possible
- Use chat history as the recovery source to determine WHEN the state existed
- Use historical file snapshots to determine WHAT the file contained

## Next Step
I am waiting for your approval before executing any recovery actions. Once approved, I will:
1. Create a complete backup of the current state
2. For each file requiring recovery, obtain the exact historical version from the pre-redesign point and restore it byte-for-byte
3. Remove the three files created during redesign
4. Verify all backend files and unaffected files remain unchanged
5. Perform functionality testing to confirm the restored pre-redesign state is working correctly

Please review this CORRECTED_RECOVERY_MAP.md document and provide your approval to proceed.