# OmniProperties Figma design prompt

## Purpose

Use this prompt to generate a **general OmniProperties design system and a small set of representative screens**, not a complete redesign of every page. The output should establish reusable visual rules for the existing React application: login, dashboard, tables, workflows, forms, modals, reports and tenant-facing views.

Reference the current visual language of [OmniOS](https://omnios.us/) and [OmniTeckno](https://www.omniteckno.com/): OmniOS’s editorial, structured and workflow-led presentation; OmniTeckno’s enterprise cybersecurity tone, dark navy surfaces, cyan technology accents, operational cards and trust-focused messaging. Treat those sites as visual references, not as layouts to copy.

## Copy-ready Figma prompt

### Figma Free-plan prompt — paste this version

```text
Design a responsive OmniProperties property-management app using the official OmniTeckno logo and approved assets. Use OmniOS for editorial hierarchy, large headings, uppercase labels, whitespace and workflow clarity. Use OmniTeckno for a dark enterprise navy shell, cyan accents, professional cards and a security-focused tone. Do not copy either website.

Create a reusable design system, not every screen. Use desktop 1440×1024, tablet 1024×1366 and mobile 390×844. Include a dark navy sidebar with logo, grouped navigation, active state and fixed logout; only navigation scrolls on small screens. Use a pale blue-gray canvas, white cards, 8px spacing, 12–16px radius, subtle borders/shadows, readable sans-serif type and restrained cyan accents. Tokens: navy #102A43, deep #0B2340, cyan #00AEEF, slate #55708C, pale #EEF5FB, border #D8E0E9, success #16834B, warning #A16207, danger #B42318. Confirm final tokens with the brand guide.

Create five sample screens: (1) secure login with logo, navy brand panel, white form, security note and error; (2) management dashboard with KPI cards, needs-attention panel, occupancy/rent trend and activity; (3) tenant or lease table with search, filters, pagination, aligned actions, copy and loading/empty/error states; (4) create-lease or convert-applicant workflow with selected-record summary, editable fields, read-only server identity, validation and confirmation; (5) tenant Browse Listings or Rent & Payments mobile view with cards, status, Apply/View Details and permission-safe empty state.

Use Auto Layout variants for buttons, inputs, filters, badges, cards, tables, pagination, modals, banners, sidebar and mobile drawer. Provide keyboard focus, labels, 44px targets, WCAG AA contrast, status text beyond color, reduced motion and accessible icon names. Keep table scrolling inside its container. Deliver Foundations, Components, Samples and Responsive/Accessibility pages for React handoff.
```

Character limit: keep this block below 2,000 characters when pasting into Figma Free plan.

```text
Design a professional responsive property-management platform called OmniProperties, branded as an official OmniTeckno product. Create a reusable Figma design system and five representative screen samples that can be extended across the existing React application.

Brand direction:
- Use the official OmniTeckno logo supplied by the product team. Never redraw, distort, recolor or invent a replacement logo.
- Combine a dark enterprise navy foundation with a crisp white application canvas and a controlled cyan technology accent.
- Suggested starting tokens: navy #102A43, deep navy #0B2340, cyan #00AEEF, bright cyan #0EA5C9, ink #102A43, slate #55708C, pale blue #EEF5FB, border #D8E0E9, success #16834B, warning #A16207, danger #B42318.
- Treat these as design-system starting values; confirm final brand tokens against the approved OmniTeckno asset and brand guidance before production.
- Use a modern geometric sans-serif for headings and a highly readable sans-serif for body text. Keep typography calm, technical and enterprise-ready.
- Use large, confident page titles, compact uppercase eyebrow labels, clear hierarchy and generous whitespace inspired by OmniOS.
- Use restrained cyan highlights, thin borders, soft shadows and dark navy panels inspired by OmniTeckno’s enterprise platform presentation.

Product personality:
- Trusted, secure, operational, precise and approachable.
- The interface should feel like an accountable business system, not a marketing landing page.
- Show clear ownership, status, evidence and next actions.
- Prefer plain labels such as “Active leases”, “Outstanding rent”, “Review application” and “Record payment”.
- Never use decorative gradients, excessive glassmorphism, novelty illustrations or neon cyberpunk effects.

Global layout:
- Desktop frame: 1440 × 1024.
- Tablet frame: 1024 × 1366.
- Mobile frame: 390 × 844.
- Persistent dark navy sidebar on desktop with the OmniTeckno logo, grouped navigation, active-link indicator and fixed logout area.
- The navigation area may scroll independently on smaller screens; the logo and logout remain stable.
- Main content uses a pale blue-gray application background, a constrained content width, 24–32 px desktop gutters and 16 px mobile gutters.
- Use an 8 px spacing system, 12–16 px corner radii, 1 px borders and consistent control heights.
- Keep tables horizontally scrollable inside their own container; never create page-level horizontal overflow.

Component system:
- Primary button: navy or cyan fill, white text, 40–44 px height, visible hover/focus/disabled states.
- Secondary button: white fill, navy text, subtle border.
- Destructive action: danger color with explicit confirmation dialog.
- Inputs: white background, slate border, clear label, helper/error text and visible keyboard focus ring.
- Status badges: compact rounded pills with readable text and color contrast; never rely on color alone.
- Cards: white surfaces with subtle border/shadow, clear heading and numeric emphasis.
- Tables: sticky or visually clear header row, aligned numeric columns, consistent row height, truncation with access to full values and action buttons aligned horizontally.
- Modals: focused title, summary, form body, validation region and predictable cancel/confirm actions.
- Icons: use a consistent outline icon family at 18–20 px; pair meaningful icons with text labels.
- Notifications: compact success/error banners that do not obscure the active form.

Create these five representative samples:

1. Secure login screen
- Dark navy split layout with the official logo and a short “Property operations, with clarity” message on the brand panel.
- White login card with username/email, password, show-password control, primary sign-in button and inline error state.
- Include a compact security note about protected access without exposing implementation details.
- Show desktop and mobile variants. On mobile, stack the brand panel above the form and keep the form immediately usable.

2. Management dashboard
- Sidebar plus top content header with page title, user role and a restrained contextual action.
- Four summary cards: portfolio properties, available units, active leases and outstanding rent.
- Add a “Needs attention” panel for pending applications, overdue rent and maintenance requests.
- Add a simple occupancy/rent trend visualization with labeled axes and an accessible text summary.
- Include a recent activity table with property, event, actor, status and timestamp.
- Use strong hierarchy and whitespace; avoid filling every area with charts.

3. Data-management table screen
- Use the Tenant or Lease page as the sample.
- Header row: title, short description, primary action and optional export/filter action.
- Filter bar with search, status, property and date controls aligned on one baseline.
- Paginated table with reference/name, property, unit, dates, amount and status columns.
- Keep Details and state-changing actions horizontally aligned on desktop and stacked cleanly on mobile.
- Provide empty, loading, error and permission-restricted states.
- Demonstrate long document/reference truncation with a copy affordance and accessible full-value tooltip.

4. Controlled workflow form and review modal
- Use “Create Lease” or “Convert Applicant” as the sample workflow.
- Present the workflow as a calm two-column desktop form: selected record summary on the left, editable fields on the right.
- Make server-owned identity fields read-only and visibly marked as copied from the approved application.
- Include date, currency, status and validation examples; show clear backend error placement.
- Add a confirmation modal for activation/deactivation/termination actions with consequences stated in plain language.
- Show a success banner and refreshed status after submission.

5. Tenant-facing mobile-first experience
- Use Browse Listings or Rent & Payments.
- Preserve the same brand tokens but simplify the navigation into a compact mobile header/drawer.
- Use listing cards or rent schedule cards with title, property, unit, amount, due date and status.
- Include a clear Apply Now or View Details action, readable empty state and permission-safe content.
- Ensure tenant screens feel related to the management portal while remaining simpler and more task-focused.

Responsive rules:
- At 1200 px and below, reduce sidebar/content spacing and allow table containers to scroll.
- At 900 px and below, collapse the sidebar into a drawer and stack dashboard cards into two columns.
- At 600 px and below, use one-column cards, full-width controls, stacked action buttons and mobile-friendly modals.
- Preserve 44 px minimum touch targets, readable 16 px form text and visible focus states.
- Do not hide critical status, permission or validation information on mobile.

Accessibility and usability:
- Meet WCAG 2.2 AA contrast targets for text, controls and status indicators.
- Use semantic headings in order, visible labels, keyboard navigation, focus trapping in modals and descriptive accessible names for icons/buttons.
- Never communicate status by color alone.
- Use plain-language validation and confirmation messages.
- Respect reduced-motion preferences and avoid essential information in animation.

Figma deliverables:
- A “Foundations” page with color, typography, spacing, radius, elevation, icon and status tokens.
- A “Components” page with buttons, inputs, select/date fields, badges, cards, table rows, pagination, modal, banner, sidebar and responsive navigation states.
- An “Application Samples” page containing the five representative samples above in desktop and mobile variants.
- Use Auto Layout, component variants, named text/color styles and reusable variables.
- Annotate key responsive breakpoints and interaction states.
- Keep the result suitable for handoff to React developers: every repeated pattern should be a component, not a one-off drawing.
```

## Suggested Figma page structure

```text
01 — Cover / OmniProperties
02 — Foundations
   Colors · Typography · Spacing · Radius · Elevation · Iconography · Status semantics
03 — Components
   Navigation · Buttons · Inputs · Filters · Cards · Tables · Pagination · Modals · Banners
04 — Application Samples
   Login · Dashboard · Tenant/Lease table · Workflow form · Tenant mobile view
05 — Responsive + Accessibility
   Breakpoints · keyboard/focus states · empty/loading/error states · contrast notes
```

## Design decisions to explain in the interview

- The dark navy shell creates a stable OmniTeckno identity while the white content canvas keeps data-heavy screens readable.
- Cyan is an accent for primary actions, focus and selected states, not a color applied to every surface.
- Large titles and uppercase eyebrow labels borrow the editorial clarity of OmniOS, while cards, security notes and operational status treatments align with OmniTeckno’s enterprise platform tone.
- The sample screens cover the highest-risk reusable patterns: authentication, dense data, state-changing workflows, dashboards and tenant mobile use.
- The design is intentionally component-first so new modules inherit the same behavior instead of receiving unrelated page-specific styling.

## Reference notes

The prompt is based on the public pages reviewed on 24 December 2026:

- [OmniOS](https://omnios.us/) — structured editorial hierarchy, uppercase section labels, connected-system layers, workflow steps and generous whitespace.
- [OmniTeckno](https://www.omniteckno.com/) — enterprise/cybersecurity positioning, dark platform imagery, cyan/blue emphasis, service/product cards and stability/security/continuity messaging.

These references inform the direction only. The final Figma file should use the approved OmniTeckno logo and confirmed brand tokens supplied by the product owner.
