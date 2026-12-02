# Competitive brief: Samsung

**Goal:** Produce a competitive-landscape brief for Samsung  
**Status:** `success`  **Grounding score:** 1.0

## Summary
Samsung Electronics is a South Korean multinational consumer electronics and semiconductor corporation operating globally across smartphones, displays, home appliances, and memory products. In consumer hardware, Samsung competes against Apple and Xiaomi in smartphones, while LG Electronics follows Samsung as the second-largest television manufacturer. In the semiconductor sector, Samsung competes with SK Hynix and Micron Technology in High Bandwidth Memory while providing contract foundry services for Apple. Financially, Samsung generated US$ 248.91 billion in revenue and US$ 32.53 billion in operating income in 2025.

## Competitors
- **Apple** - Major rival in global smartphones that also outsources chip production to contract foundries including Samsung. [e6, e10]
- **SK Hynix** - South Korean semiconductor competitor in flash memory and High Bandwidth Memory that surpassed Samsung Electronics in market cap. [e3, e11, e12]
- **LG Electronics** - Primary competitor in consumer home appliances and televisions, standing as the world's second-largest TV maker behind Samsung. [e4]
- **Xiaomi** - Global smartphone competitor ranking as the third-largest seller behind Apple and Samsung as of 2025. [e6]
- **Micron Technology** - Semiconductor competitor alongside Samsung in memory products including High Bandwidth Memory and flash memory. [e11, e12]

## Derived metrics (calculator tool)
| Metric | Expression | Value |
|---|---|---|
| Samsung 2025 Operating Margin (USD) | `32.53 / 248.91` | 0.13 |
| Samsung 2025 Net Margin (USD) | `33.73 / 248.91` | 0.14 |
| Samsung 2025 Equity to Assets Ratio (USD) | `325.55 / 423` | 0.77 |
| Difference between Samsung Net Income and Operating Income in 2025 (USD billion) | `33.73 - 32.53` | 1.20 |
| Difference between Android and Windows global OS market share | `34.9 - 29.98` | 4.92 |
| Difference between Android and iOS mobile market share | `72 - 28` | 44.00 |

## Findings (each verified against its cited source)
- Samsung Electronics Co., Ltd. is a South Korean multinational consumer electronics and semiconductor corporation. [e1]
- LG Electronics is the world's second largest television manufacturer behind Samsung Electronics. [e4]
- Xiaomi is the third-largest smartphone seller in the world as of 2025, behind Apple and Samsung. [e6]
- In May 2019, the biggest smartphone companies (by market share) were Samsung, Huawei and Apple, respectively. [e7]
- Apple designs its chips in-house but outsources production to contract foundries including TSMC and Samsung. [e10]
- In 2025, the world's largest manufacturers of HBM include SK Hynix, Samsung Electronics, and Micron Technology. [e11]
- Samsung Electronics reported revenue of US$ 248.91 billion and operating income of US$ 32.53 billion in 2025. [e13]
- Samsung Electronics recorded net income of US$ 33.73 billion in 2025. [e13]

## Caveats / limitations
- Evidence relies on general high-level summaries and snippets rather than full financial reports for all competitors.
- Smartphone market share rankings vary across different reported timeframes (e.g., 2019, 2025, Q1 2026).

## What the agent did
| Step | Tool | Status | Retries | Note |
|---|---|---|---|---|
| s1 | web_search | ok | 1 | 5 results: https://en.wikipedia.org/?curid=46445426; https://en.wikipedia.org/?curid=41381138; https://en.wiki |
| s2 | web_search | ok | 0 | 5 results: https://en.wikipedia.org/?curid=33454300; https://en.wikipedia.org/?curid=11381701; https://en.wiki |
| s3 | web_search | ok | 0 | 2 results: https://en.wikipedia.org/?curid=44636056; https://en.wikipedia.org/?curid=14617 |
| s4 | fetch_page | ok | 1 | fetched 6000 chars from https://en.wikipedia.org/?curid=46445426 (title: 'Samsung Electronics - Wikipedia') |
| s5 | fetch_page | ok | 1 | fetched 6000 chars from https://en.wikipedia.org/?curid=11381701 (title: 'Usage share of operating systems - W |
| s6 | fetch_page | ok | 0 | fetched 6000 chars from https://en.wikipedia.org/?curid=44636056 (title: 'High Bandwidth Memory - Wikipedia') |
| c1 | calculator | ok | 0 | 32.53 / 248.91 = 0.13068980756096582 |
| c2 | calculator | ok | 0 | 33.73 / 248.91 = 0.13551082720662086 |
| c3 | calculator | ok | 0 | 325.55 / 423 = 0.7696217494089834 |
| c4 | calculator | ok | 0 | 33.73 - 32.53 = 1.1999999999999957 |
| c5 | calculator | ok | 0 | 34.9 - 29.98 = 4.919999999999998 |
| c6 | calculator | ok | 0 | 72 - 28 = 44 |

Stats: {'fixes': 2, 'recovered_steps': 3, 'retries': 1, 'elapsed_seconds': 118.95}

## Sources
- [e1] (snippet) Samsung Electronics - https://en.wikipedia.org/?curid=46445426
- [e2] (snippet) Electronics industry in Bangladesh - https://en.wikipedia.org/?curid=41381138
- [e3] (snippet) Economy of South Korea - https://en.wikipedia.org/?curid=27024
- [e4] (snippet) LG Electronics - https://en.wikipedia.org/?curid=656589
- [e5] (snippet) NEC - https://en.wikipedia.org/?curid=383687
- [e6] (snippet) Xiaomi - https://en.wikipedia.org/?curid=33454300
- [e7] (snippet) Usage share of operating systems - https://en.wikipedia.org/?curid=11381701
- [e8] (snippet) History of smartphones - https://en.wikipedia.org/?curid=81060962
- [e9] (snippet) Smartphone - https://en.wikipedia.org/?curid=167079
- [e10] (snippet) Apple silicon - https://en.wikipedia.org/?curid=32327247
- [e11] (snippet) High Bandwidth Memory - https://en.wikipedia.org/?curid=44636056
- [e12] (snippet) Intel - https://en.wikipedia.org/?curid=14617
- [e13] (page) Samsung Electronics - Wikipedia - https://en.wikipedia.org/?curid=46445426
- [e14] (page) Usage share of operating systems - Wikipedia - https://en.wikipedia.org/?curid=11381701
- [e15] (page) High Bandwidth Memory - Wikipedia - https://en.wikipedia.org/?curid=44636056

## Assumptions
- The scope centers primarily on Samsung Electronics, the core operating entity for consumer tech and semiconductors.
- Data from 2025 and 2026 provides the most accurate reflection of current market dynamics and competitor standings.
