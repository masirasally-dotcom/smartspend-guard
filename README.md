# SmartSpend Guard

![SmartSpend Guard CI](https://github.com/masirasally-dotcom/smartspend-guard/actions/workflows/ci.yml/badge.svg)

SmartSpend Guard is a full-stack personal finance discipline platform designed to prevent budget overruns proactively rather than simply tracking expenses after the fact. It combines a simulated banking transaction engine, rule-based spending controls, mathematical forecasting, and multi-user authentication inside an interactive dashboard.
Key Capabilities
Banking API & MCC Simulator: Processes mock card transactions using Merchant Category Codes (MCC) and supports user-defined recategorization rules that persist per merchant.
Finite State Machine (FSM) Guardrails: Tracks every budget category across NORMAL, WARNING (≥ 80%), and RESTRICTED (≥ 100%) states, enforcing three customizable controls: Level 1 Soft Alerts, Level 2 24-hour Impulse Friction (PENDING_24H cooling-off queue), and Level 3 Hard Locks.
Break-Glass 2FA Override: Requires a time-limited one-time password (OTP) and a written rationale to bypass a Hard Lock, recording every exception in an audit ledger.
Predictive Analytics & Math Workbench: Estimates daily burn rate, projected Day-30 spend, and breach dates via spend-series forecasting, computes month-end risk probabilities with Markov chains, calculates a composite Financial Health Score, and runs configurable Monte Carlo simulations (100–5,000 synthetic accounts, defaulting to 1,000).
Micro-Savings Auto-Diverter: Calculates unused daily budget pace surplus and transfers it into a locked emergency savings vault.
Authentication & Data Isolation (v2.0): Secures accounts with salted PBKDF2-HMAC-SHA256 password hashing (600,000 iterations), constant-time verification, HS256 JWT Bearer tokens, and strict per-user SQLite scoping, with each new account seeded with Day 1–10 demo data.
Tech Stack
Frontend: React, Vite, Tailwind CSS v4, Recharts, Lucide React
Backend: Python 3, FastAPI, NumPy, PyJWT, SQLite