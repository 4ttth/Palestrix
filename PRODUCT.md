# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Students** (undergraduates, primarily Holy Angel University BSCS/IT sections): open ephemeral labs, work through Academy paths, compete in the CTF arena, earn Palestras. Usually on a laptop, in class or at home, often over SSH or a browser console beside the UI.
- **Teachers**: publish labs and courses, grade assignments (autograde + gradebook), run CTF events, without touching infrastructure.
- **Administrators / superadmins**: run the range from one console (tenants, quotas, Proxmox capacity, NetBird access).
- **Landing-page audience (confirmed)**: students, faculty / research panel, and school administrators, all three. The page must make a student want in, and make faculty and administrators trust it as rigorous institutional infrastructure.

## Product Purpose

A gamified, multitenant, deployment-agnostic cyber training range for institutional learning, assembled entirely from open-source components. Students train on real but ephemeral VMs and containers; every class section is an isolated tenant with its own network and quota. It is the software artifact of an undergraduate research study at Holy Angel University; the paper is the contract.

## Positioning

Real machines, not slides: each student gets an actual Proxmox VM or Docker container provisioned on request, network-isolated per tenant, graded automatically, and reaped on a TTL, on hardware the school owns.

## Operating Context

Labs are reached by SSH (NetBird overlay) or noVNC. Instances move through four states: provisioning, running, stopped, expired. Academy paths (SOC Analyst, Web Exploitation, Network Defense, Digital Forensics) gate lessons on labs and capstones. CTF events run jeopardy-style with first bloods. A malware sandbox detonates samples in an air-gapped VM and maps findings to MITRE ATT&CK. Canvas LMS via LTI 1.3. A static demo build (sample data only) is published at works.ssecka.tech/p/palestrix.

## Capabilities and Constraints

- Next.js 15 + Tailwind 4 frontend; FastAPI backend; versioned REST API with webhooks; plugin framework with UI slots.
- Roles: student, teacher, administrator, superadmin.
- Terminology: Palestras (the single currency), streaks, first blood, TTL, tenant, lab, path, module, capstone, writeup.
- Every app screen must work in demo mode (lib/demo fixtures) and in the real deployment.

## Brand Commitments

- Name is written **PalestrIX** (capital IX).
- Prior theme (Geist, electric-blue accent, amber Palestras, pastel state pairs) is **not binding**; the user approved replacing it. Keep the meanings: one action colour, one currency colour, four distinguishable instance states.

## Evidence on Hand

- Real: architecture and feature docs under docs/, backend test suite, demo fixtures (lib/demo/fixtures.ts), open-source stack logos (lib/demo/assets).
- Not on hand: testimonials, adoption numbers, institutional endorsements beyond the HAU research context. Do not fabricate them.

## Product Principles

1. Show the real machine: proof comes from live-looking range activity, not marketing claims.
2. Progress must feel earned and legible, to the student and to whoever grades them.
3. Isolation and safety are part of the product, so they should be visible.
4. Calm where people work, bold where people decide.

## Accessibility & Inclusion

Standard WCAG 2.2 AA; respect prefers-reduced-motion for all animation.
