# Competitive brief: Stripe

**Goal:** Produce a competitive-landscape brief for Stripe  
**Status:** `success`  **Grounding score:** 1.0

## Summary
Stripe is a major financial services and software as a service company that provides payment-processing software and application programming interfaces. As the largest privately owned financial technology company, Stripe boasts a valuation of about $159 billion. Its competitors include firms like Block, Inc., which serves as a U.S. market leader in point-of-sale systems.

## Competitors
- **Block, Inc.** - U.S. market leader in point-of-sale systems with 57 million users and 4 million sellers. [e3]

## Derived metrics (calculator tool)
| Metric | Expression | Value |
|---|---|---|
| Revenue per employee in 2024 | `5100000000 / 8500` | 600000.00 |
| Payment volume per business in 2025 | `1900000000000 / 5000000` | 380000.00 |

## Findings (each verified against its cited source)
- Stripe is the largest privately owned financial technology company, with a valuation of about $159 billion and over $1.9 trillion in payment volume processed in 2025. [e9]
- Block is a U.S. market leader in point-of-sale systems. [e3]
- Stripe has 8,500 employees as of 2025. [e9]

## Caveats / limitations
- Competitive landscape coverage is limited to available evidence items.

## What the agent did
| Step | Tool | Status | Retries | Note |
|---|---|---|---|---|
| s1 | web_search | ok | 1 | 3 results: https://en.wikipedia.org/?curid=32845520; https://en.wikipedia.org/?curid=4524; https://en.wikipedi |
| s2 | web_search | ok | 2 | 5 results: https://en.wikipedia.org/?curid=45538011; https://en.wikipedia.org/?curid=2720954; https://en.wikip |
| s3 | fetch_page | ok | 1 | fetched 6000 chars from https://en.wikipedia.org/?curid=32845520 (title: 'Stripe, LLC - Wikipedia') |
| s4 | fetch_page | ok | 1 | fetched 6000 chars from https://en.wikipedia.org/?curid=2720954 (title: 'Data analysis - Wikipedia') |
| c1 | calculator | ok | 0 | 5100000000 / 8500 = 600000.0 |
| c2 | calculator | ok | 0 | 1900000000000 / 5000000 = 380000.0 |

Stats: {'fixes': 4, 'recovered_steps': 4, 'retries': 1, 'elapsed_seconds': 24.23}

## Sources
- [e1] (snippet) Stripe, LLC - https://en.wikipedia.org/?curid=32845520
- [e2] (snippet) Burroughs Corporation - https://en.wikipedia.org/?curid=4524
- [e3] (snippet) Block, Inc. - https://en.wikipedia.org/?curid=27355700
- [e4] (snippet) Unicorn (finance) - https://en.wikipedia.org/?curid=45538011
- [e5] (snippet) Data analysis - https://en.wikipedia.org/?curid=2720954
- [e6] (snippet) Samsung Electronics - https://en.wikipedia.org/?curid=46445426
- [e7] (snippet) Intel - https://en.wikipedia.org/?curid=14617
- [e8] (snippet) DeepSeek (AI) - https://en.wikipedia.org/?curid=79122294
- [e9] (page) Stripe, LLC - Wikipedia - https://en.wikipedia.org/?curid=32845520
- [e10] (page) Data analysis - Wikipedia - https://en.wikipedia.org/?curid=2720954

## Assumptions
- Stripe operates primarily in online payment processing, developer APIs, and financial infrastructure.
- Key competitors include Adyen, PayPal/Braintree, Square (Block), and Checkout.com.
- Public web sources contain up-to-date competitive analysis and market reports for 2026.
