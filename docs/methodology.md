# Methodology

How Glint gets its numbers, what it leaves out, and where its numbers can mislead. Every metric's formula is in the [metric dictionary](metrics.md), with a worked example from a real build in [metric-examples.md](metric-examples.md). The same text appears on the app's `/about` page (`web/src/content/methodology.ts`). Keep the two in step: a web test checks they have the same section headings.

**Educational tool. Not investment advice.**

## Data sources and tiers

- **Tier 1: SEC EDGAR filings.** Every fundamental number comes from the XBRL facts companies file with the SEC (10-K, 10-Q, 20-F, 40-F). Glint reads the SEC's nightly bulk files (`companyfacts.zip`, `submissions.zip`) and the SEC's ticker-to-exchange list.
- **Tier 2: market prices.** Daily end-of-day closes from a price provider, never intraday. Every number that uses a price (market cap, P/E, yields, EV multiples) is labelled with its price date.
- A price number never overwrites a filing number. If prices are missing, price-based metrics are missing (—). A company with no price history also has no trading volume, so the default liquidity floor leaves it out of the universe. Turn the floor off to screen it on fundamentals alone.
- Glint computes every ratio itself from those inputs. It never imports a ratio someone else computed, and AI never supplies a number.
- Every page shows the date of the SEC bulk file, the price date and the build id.

## Universe rules

The default universe is every company (one row per SEC CIK, not per ticker) with a ticker on NYSE, Nasdaq, NYSE American or the Texas Stock Exchange.

**Left out by default** (each is a toggle):

- SPACs and blank checks (SIC 6770)
- Funds and trusts (SIC 6722, 6726)
- Shell companies (set by hand: the bulk data has no shell flag)
- Issuers with no listed common stock: every ticker is a debt or preferred security (bonds, notes, preferreds)
- OTC listings
- Companies with no XBRL financial facts
- Companies below the average daily dollar volume floor (default $1M over the last 3 months)
- Companies whose latest annual report is more than 15 months old (`freshness.stale_annual_report_months`). Turn the toggle on to include them, marked **STALE**.

**Included but labelled:**

- Banks, insurers and capital-markets firms, with sector rules for metrics that don't apply to them (see the applicability matrix)
- REITs
- Foreign private issuers (20-F and 40-F filers), with the limits below

Every screen shows how many companies are in the universe and, step by step, how many each filter removes and how many it removed because the value was missing.

**Share classes.** GOOG and GOOGL are one company. The primary ticker is the most liquid class. Market cap adds up every class at its own price where the classes trade at different prices (Berkshire), from a hand-maintained list (`config/share_classes.yaml`).

## Period rules

- **TTM (trailing twelve months)** is used for flows such as revenue, earnings and cash flow. It is the sum of the last four quarters, which must run back to back. Companies don't file a fourth quarter on its own, so Q4 = the fiscal year − the first nine months. If a quarter can't be built, TTM = the fiscal year + this year-to-date − last year's year-to-date of the same length. If none of that works, TTM is missing.
- **MRQ (most recent quarter)** is used for balance-sheet items such as cash, debt and equity: the value at the latest balance-sheet date.
- **FY** means fiscal-year series, used for multi-year tests (3- and 5-year growth, the Piotroski F-score, the five-year dividend record).
- **Averages** of balance-sheet items (for example in ROIC, ROA and the accruals ratio) are (now + one year earlier) / 2. The year-earlier value must be within 45 days of the same date a year before, or the metric is missing.
- **One date per company.** Every TTM metric for a company uses the same TTM end, and every balance-sheet metric uses the same MRQ date. If an item has no value at that date, it's missing. Glint never quietly uses an older value.
- Periods are identified by their start and end dates, not by the fiscal-year label on the filing. A 10-K's comparative columns carry the new filing's label.
- Restatements: the latest-filed value for a period wins.

## Applicability matrix

Some metrics don't mean anything for some kinds of company. Glint shows those as **n/m** (not meaningful), not as a number, and they never pass a filter.

| Metric group | Banks | Insurance | Capital markets | REITs | Utilities | Foreign filers |
|---|---|---|---|---|---|---|
| Gross margin, DIO/DPO/cash conversion cycle | n/m | n/m | n/m | ok | ok | ok |
| EV-based (EV/EBIT, EBIT/EV, EV/EBITDA, EV/Sales), net debt / EBITDA | n/m | n/m | n/m | ok (FFO not available) | ok | n/m* |
| Current and quick ratio | n/m | n/m | n/m | ok | ok | ok |
| ROIC, Greenblatt ROC | n/m | n/m | n/m | ok | ok | ok |
| Altman Z | n/m | n/m | n/m | n/m | ok | n/m* |
| Piotroski F | n/m | n/m | ok | ok | ok | ok |
| P/E, P/B, ROE, dividend metrics | ok | ok | ok | ok (P/E is a weak REIT measure) | ok | n/m* |

\* Price-based metrics for foreign filers, until currency conversion and ADR ratios are added. The matrix is set per metric in `config/metrics.yaml` and listed in the [metric dictionary](metrics.md).

## Missing and not-meaningful values

Glint never fills a gap with an estimate or a zero. Every empty cell carries a reason.

| Shown as | Code | In plain English |
|---|---|---|
| — | `MISSING_INPUT` | A number the formula needs isn't in the company's filings. The note names it. |
| — | `INSUFFICIENT_HISTORY` | Not enough periods yet: for example fewer than four quarters, fewer than five fiscal years, or less than a year of prices. |
| — | `STALE_DATA` | The inputs are older than the freshness limit, so the value would describe a different moment. |
| — | `SMALL_PEER_GROUP` | You asked for a comparison within a sector, but the sector has too few companies in the universe (fewer than 5, `metrics.small_peer_group_min`). |
| n/m | `NEGATIVE_DENOMINATOR` | The ratio would divide by zero or a negative number: P/E with a loss, P/B with negative equity. |
| n/m | `NOT_APPLICABLE_SECTOR` | The metric doesn't apply to this kind of business (see the matrix above). |
| n/m | `FOREIGN_PRICE_BASIS` | A foreign filer whose shares or currency don't match the US price, so a price ratio would mix bases. |
| n/m | `NO_INTEREST_EXPENSE` | Interest expense is reported as zero, or the company reports no debt, so interest coverage has nothing to cover. If interest expense simply isn't tagged, the value is missing (—) instead. |
| value ⓘ | `DERIVED_INPUT` | The value is real, but one input was derived (for example gross profit = revenue − cost of revenue). |
| value ⓘ | `ASSUMED_TAX_RATE` | The value is real, but ROIC used the 21% statutory tax rate because pretax income was zero or negative, so the company's own rate couldn't be worked out. |

In a screen, a missing or n/m value fails its filter unless the filter says "missing passes". The funnel counts those removals separately.

## Sectors (SIC-based, not GICS)

- Sectors come from the SIC code a company registered with the SEC, mapped to Glint's 14 sectors in `config/sectors.yaml`. They are **not GICS** (licensed by MSCI and S&P), and the app labels them "Sector (SIC-based)".
- SIC codes are chosen at registration and can be years out of date. A company that has changed business may sit in its old sector. Glint's Technology sector, for example, includes hardware and semiconductor makers as well as software.
- Manual corrections live in `config/sector_overrides.yaml`, each with a reason, and every one is listed on the `/about` page:
  - `QVCG`: kind operating (temporary, review by 2026-11-30). QVC, Inc. (wholly owned) became the listed QVC Group, Inc. on 2026-08-04, and its latest 10-Q still reports 1 share and no EPS, which would otherwise mark it as having no listed common stock.
  - `MELI`: sector Consumer Discretionary. Registered under SIC 7389 (business services, a catch-all), but the 10-K calls it "the leading online commerce and fintech ecosystem in Latin America" (10-K for FY2025, accn 0001099590-26-000006).
  - `NUTX`: sector Health Care. Registered under SIC 7389 (business services, a catch-all), but operates 26 hospital facilities, including micro-hospitals and specialty hospitals, plus physician networks (10-K for FY2025, accn 0001628280-26-015168).
  - `EBAY`: sector Consumer Discretionary. Registered under SIC 7389 (business services, a catch-all), but the 10-K calls it "a global commerce leader and third-party marketplace" (10-K for FY2025, accn 0001065088-26-000027).
  - `ETSY`: sector Consumer Discretionary. Registered under SIC 7389 (business services, a catch-all), but it operates "two-sided online marketplaces that connect millions of creative entrepreneurs with buyers around the world" (10-K for FY2025, accn 0001370637-26-000019).
  - `PYPL`: sector Technology. Registered under SIC 7389 (business services, a catch-all), but its "products are designed to enable digital payments" (10-K for FY2025, accn 0001633917-26-000024).
  - `EXPE`: sector Consumer Discretionary. Registered under SIC 4700 (Transportation Services), but its 10-K says "Expedia Group, Inc. is the global travel marketplace" (10-K for the year to 2025-12-31, accn 0001324424-26-000008). Online travel sits with hotels (MAR, HLT; SIC 7011) in Consumer Discretionary, not with freight (XPO, SIC 4700).
  - `BKNG`: sector Consumer Discretionary. Registered under SIC 4700 (Transportation Services), but its 10-K says "seamlessly connecting them with our travel service provider partners" (10-K for the year to 2025-12-31, accn 0001075531-26-000009). Online travel sits with hotels (MAR, HLT; SIC 7011) in Consumer Discretionary, as EXPE does.
  - `ABNB`: sector Consumer Discretionary. Registered under SIC 7340 (Services-To Dwellings & Other Buildings), but its 10-K says "We operate a global marketplace connecting guests with stays, experiences, and services" (10-K for the year to 2025-12-31, accn 0001559720-26-000004). Lodging sits with hotels (MAR, HLT; SIC 7011) in Consumer Discretionary; SIC 7340 is building services.
  - `RCL`: sector Consumer Discretionary. Registered under SIC 4400 (Water Transportation), but its 10-K says "We are a vacation industry leader, owning and operating three global cruise vacation brands" (10-K for the year to 2025-12-31, accn 0000884887-26-000007). Cruises are leisure travel, with hotels (MAR, HLT; SIC 7011) in Consumer Discretionary, not freight shipping.
  - `CCL`: sector Consumer Discretionary. Registered under SIC 4400 (Water Transportation), but its 10-K says "We are the largest global cruise company, and among the largest leisure travel companies" (10-K for the year to 2025-11-30, accn 0000815097-26-000007). Cruises are leisure travel, with hotels (MAR, HLT; SIC 7011) in Consumer Discretionary, as RCL is.
  - `NKE`: sector Consumer Discretionary. Registered under SIC 3021 (Rubber & Plastics Footwear), but its 10-K says "Our principal business activity is the design, development and worldwide marketing and selling of athletic footwear, apparel, equipment, accessories and services" (10-K for the year to 2026-05-31, accn 0000320187-26-000088). Branded apparel sits with RL (SIC 2320) in Consumer Discretionary; SIC 3021 puts it with rubber and plastics makers.
  - `TPR`: sector Consumer Discretionary. Registered under SIC 3100 (Leather & Leather Products), but its 10-K says "is a global house of iconic accessories and lifestyle brands" (10-K for the year to 2026-06-27, accn 0001116132-26-000018). Branded fashion sits with RL (SIC 2320) in Consumer Discretionary; SIC 3100 puts it with leather makers.
  - `SN`: sector Consumer Discretionary. Registered under SIC 3630 (Household Appliances), but its 10-K says "the sale of the Company’s small household appliances, which are sold under two brands, Shark and Ninja" (10-K for the year to 2025-12-31, accn 0001957132-26-000015). Consumer household products sit in Consumer Discretionary (SIC 3600s household appliances are mapped with industrial electrical equipment).
  - `A`: sector Health Care. Registered under SIC 3826 (Laboratory Analytical Instruments), but its 10-K says "is a global leader in life sciences, diagnostics and applied markets" (10-K for the year to 2025-10-31, accn 0001090872-25-000087). Life-science and diagnostics tools sit with IDXX (SIC 2835) and the labs (LH, DGX; SIC 8071) in Health Care.
  - `TMO`: sector Health Care. Registered under SIC 3829 (Measuring & Controlling Devices, NEC), but its 10-K says "We serve customers working in pharmaceutical and biotech companies, hospitals and clinical diagnostic labs" (10-K for the year to 2025-12-31, accn 0000097745-26-000018). Life-science tools and services sit in Health Care, as A does.
  - `DHR`: sector Health Care. Registered under SIC 3823 (Industrial Instruments For Measurement, Display, and Control), but its 10-K says "leadership positions in the biotechnology, life sciences and diagnostics sectors" (10-K for the year to 2025-12-31, accn 0000313616-26-000062). Life-science and diagnostics tools sit in Health Care, as A and TMO do.
  - `ILMN`: sector Health Care. Registered under SIC 3826 (Laboratory Analytical Instruments), but its 10-K says "We are a global leader in sequencing- and array-based solutions for genetic and genomic analysis" (10-K for the year to 2025-12-28, accn 0001110803-26-000024). Genomic analysis for research and clinical use sits in Health Care, as A and TMO do.
  - `IQV`: sector Health Care. Registered under SIC 8731 (Services-Commercial Physical & Biological Research), but its 10-K says "IQVIA is a leading global provider of clinical research services, commercial insights and healthcare intelligence to the life sciences and healthcare industries" (10-K for the year to 2025-12-31, accn 0001628280-26-008322). Clinical research services sit in Health Care; SIC 8731 is mapped to engineering services.
  - `INCY`: sector Health Care. Registered under SIC 8731 (Services-Commercial Physical & Biological Research), but its 10-K says "Incyte is a global biopharmaceutical company engaged in the discovery, development and commercialization of proprietary therapeutics" (10-K for the year to 2025-12-31, accn 0000879169-26-000010). A biopharma company sits with the drug makers (SIC 2834–2836) in Health Care.
  - `MCK`: sector Health Care. Registered under SIC 5122 (Wholesale-Drugs, Proprietaries & Druggists' Sundries), but its 10-K says "We are a diversified healthcare services leader" (10-K for the year to 2026-03-31, accn 0000927653-26-000069). Drug distribution sits in Health Care, next to CVS; SIC 5122 is mapped to wholesale.
  - `COR`: sector Health Care. Registered under SIC 5122 (Wholesale-Drugs, Proprietaries & Druggists' Sundries), but its 10-K says "Cencora is one of the largest global pharmaceutical sourcing and distribution services companies" (10-K for the year to 2026-09-30, accn 0001140859-26-000044). Drug distribution sits in Health Care, as MCK does.
  - `CAH`: sector Health Care. Registered under SIC 5122 (Wholesale-Drugs, Proprietaries & Druggists' Sundries), but its 10-K says "is a global healthcare services and products company" (10-K for the year to 2026-06-30, accn 0000721371-26-000038). Drug and medical-product distribution sits in Health Care, as MCK does.
  - `CVS`: sector Health Care. Registered under SIC 5912 (Retail-Drug Stores and Proprietary Stores), but its 10-K says "is a leading health solutions company" (10-K for the year to 2025-12-31, accn 0000064803-26-000010). Its health-benefits and pharmacy-benefits businesses sit with the health plans (UNH, CI) and HCA in Health Care, not retail.
  - `LRCX`: sector Technology. Registered under SIC 3559 (Special Industry Machinery, NEC), but its 10-K says "We are a global supplier of innovative wafer fabrication equipment and services to the semiconductor industry" (10-K for the year to 2026-06-28, accn 0000707549-26-000037). Semiconductor equipment sits with AMAT (SIC 3674) in Technology.
  - `KLAC`: sector Technology. Registered under SIC 3827 (Optical Instruments & Lenses), but its 10-K says "are suppliers of industry-leading equipment and services that enable innovation throughout the electronics industry" (10-K for the year to 2026-06-30, accn 0000319201-26-000027). Semiconductor equipment sits with AMAT (SIC 3674) in Technology.
  - `TER`: sector Technology. Registered under SIC 3825 (Instruments For Meas & Testing of  Electricity & Elec Signals), but its 10-K says "We are a leading global provider of automated test equipment and robotics products" (10-K for the year to 2025-12-31, accn 0001193125-26-059002). Semiconductor test equipment sits with AMAT (SIC 3674) in Technology.
  - `MA`: sector Technology. Registered under SIC 7389 (Services-Business Services, NEC), but its 10-K says "Mastercard is a technology company in the global payments industry" (10-K for the year to 2025-12-31, accn 0001141391-26-000013). Payment networks sit with PYPL (override), XYZ (SIC 7372) and TOST (SIC 7374) in Technology.
  - `V`: sector Technology. Registered under SIC 7389 (Services-Business Services, NEC), but its 10-K says "Visa is one of the world’s leaders in digital payments" (10-K for the year to 2026-09-30, accn 0001403161-26-000134). Payment networks sit in Technology, as MA and PYPL do.
  - `FISV`: sector Technology. Registered under SIC 7389 (Services-Business Services, NEC), but its 10-K says "is a leading global provider of payments and financial services technology solutions" (10-K for the year to 2025-12-31, accn 0000798354-26-000009). Payments technology sits in Technology, as MA and PYPL do.
  - `GPN`: sector Technology. Registered under SIC 7389 (Services-Business Services, NEC), but its 10-K says "We are a leading payments technology company delivering innovative software and services" (10-K for the year to 2025-12-31, accn 0001123360-26-000008). Payments technology sits in Technology, as MA and PYPL do.
  - `CPAY`: sector Technology. Registered under SIC 7389 (Services-Business Services, NEC), but its 10-K says "Corpay provides a broad suite of payment and spend management solutions" (10-K for the year to 2025-12-31, accn 0001175454-26-000018). Payments technology sits in Technology, as MA and PYPL do.
  - `ACN`: sector Technology. Registered under SIC 7389 (Services-Business Services, NEC), but its 10-K says "Accenture is a business reinvention and technology company" (10-K for the year to 2026-08-31, accn 0001467373-26-000049). IT services sit with CTSH (SIC 7371) in Technology.
  - `BR`: sector Technology. Registered under SIC 7389 (Services-Business Services, NEC), but its 10-K says "is a global financial technology leader powering investing, corporate governance, and communications" (10-K for the year to 2026-06-30, accn 0001628280-26-052243). Financial technology services sit with CTSH (SIC 7371) and FISV in Technology.
  - `PAYX`: sector Technology. Registered under SIC 8700 (Services-Engineering, Accounting, Research, Management), but its 10-K says "providing comprehensive technology and advisory solutions in human resources (“HR”), payroll processing" (10-K for the year to 2026-05-31, accn 0001193125-26-307785). Payroll and HR software sits with ADP (SIC 7374) and WDAY in Technology.
  - `CDW`: sector Technology. Registered under SIC 5961 (Retail-Catalog & Mail-Order Houses), but its 10-K says "is a leading multi-brand provider of information technology (“IT”) solutions to business, government, education, and healthcare customers" (10-K for the year to 2025-12-31, accn 0001402057-26-000011). Business IT solutions sit in Technology; SIC 5961 puts it with consumer mail-order retail.
  - `SNX`: sector Technology. Registered under SIC 5045 (Wholesale-Computers & Peripheral Equipment & Software), but its 10-K says "a leading global distributor and solutions aggregator for the information technology ("IT") ecosystem" (10-K for the year to 2025-11-30, accn 0001628280-26-003598). IT distribution sits in Technology with CDW, so the two peers are compared side by side.
  - `COHR`: sector Technology. Registered under SIC 3827 (Optical Instruments & Lenses), but its 10-K says "develops, manufactures, and markets lasers, transceivers, and other optical and optoelectronic devices" (10-K for the year to 2026-06-30, accn 0000820318-26-000020). Optical components and transceivers sit with LITE (SIC 3669) in Technology.
  - `TEL`: sector Technology. Registered under SIC 5065 (Wholesale-Electronic Parts & Equipment, NEC), but its 10-K says "our broad range of connectivity and sensor solutions enable the distribution of power, signal, and data" (10-K for the year to 2026-09-25, accn 0001104659-26-124497). Connectors and sensors sit with APH (SIC 3678) in Technology; it manufactures, it isn't a wholesaler (SIC 5065).
  - `ROP`: sector Technology. Registered under SIC 3823 (Industrial Instruments For Measurement, Display, and Control), but its 10-K says "We operate market leading businesses that design and develop vertical software and technology enabled products" (10-K for the year to 2025-12-31, accn 0000882835-26-000009). Vertical software sits with the software companies (SIC 7372) in Technology.
  - `MMM`: sector Industrials. Registered under SIC 3841 (Surgical & Medical Instruments & Apparatus), but its 10-K says "3M is a diversified technology company with a global presence" (10-K for the year to 2025-12-31, accn 0000066740-26-000014). Its businesses are Safety and Industrial, Transportation and Electronics, and Consumer, with no health-care segment since the Solventum spin-off; industrial conglomerates sit with HON and GE in Industrials.
  - `HUBB`: sector Industrials. Registered under SIC 3670 (Electronic Components & Accessories), but its 10-K says "Hubbell is a world-class manufacturer of electrical and utility solutions" (10-K for the year to 2025-12-31, accn 0001628280-26-007500). Electrical equipment sits with EMR and ETN (SIC 3590–3600) in Industrials.
  - `HWM`: sector Industrials. Registered under SIC 3350 (Rolling Drawing & Extruding of  Nonferrous Metals), but its 10-K says "Howmet is a leading global provider of advanced engineered solutions for the aerospace and transportation industries" (10-K for the year to 2025-12-31, accn 0000004281-26-000012). Aerospace components sit with TDG and RTX (SIC 3724–3728) in Industrials, not with metal producers.
  - `CTAS`: sector Industrials. Registered under SIC 2320 (Men's & Boys' Furnishgs, Work Clothg, & Allied Garments), but its 10-K says "helps more than one million businesses of all types and sizes" (10-K for the year to 2026-05-31, accn 0000723254-26-000028). Uniform rental and facility services for businesses sit in Industrials (business services); SIC 2320 puts it with apparel makers.
  - `FAST`: sector Industrials. Registered under SIC 5200 (Retail-Building Materials, Hardware, Garden Supply), but its 10-K says "We began with a marketing strategy of supplying threaded fasteners to customers through a branch network" (10-K for the year to 2025-12-31, accn 0000815556-26-000009). Industrial distribution sits with GWW (SIC 5000) in Industrials; SIC 5200 puts it with home-improvement retail.
  - `SHW`: sector Materials. Registered under SIC 5200 (Retail-Building Materials, Hardware, Garden Supply), but its 10-K says "is engaged in the development, manufacture, distribution and sale of paint, coatings and related products" (10-K for the year to 2025-12-31, accn 0000089800-26-000008). A paint and coatings maker sits with PPG (SIC 2851) in Materials; SIC 5200 is home-improvement retail.
  - `AMCR`: sector Materials. Registered under SIC 3990 (Miscellaneous Manufacturing Industries), but its 10-K says "we are the global leader in developing and producing responsible primary consumer packaging and dispensing solutions" (10-K for the year to 2026-06-30, accn 0001748790-26-000022). Packaging sits with PKG and SW (SIC 2650) in Materials.
  - `ECL`: sector Materials. Registered under SIC 2840 (Soap, Detergents, Cleang Preparations, Perfumes, Cosmetics), but its 10-K says "we are a global leader in water, hygiene and infection prevention solutions and services" (10-K for the year to 2025-12-31, accn 0001104659-26-018357). Business-to-business chemical solutions sit in Materials; SIC 2840 puts it with consumer soaps and cosmetics.
  - `KMB`: sector Consumer Staples. Registered under SIC 2670 (Converted Paper & Paperboard Prods (No Contaners/Boxes)), but its 10-K says "We are a global company focused on delivering essential products and solutions that solve unmet consumer needs" (10-K for the year to 2025-12-31, accn 0001628280-26-007567). Consumer personal-care and tissue products sit with PG and CL (SIC 2840–2844) in Consumer Staples, not paper mills.
  - `SYY`: sector Consumer Staples. Registered under SIC 5140 (Wholesale-Groceries & Related Products), but its 10-K says "is the global leader in selling, marketing and distributing food and related products" (10-K for the year to 2026-06-27, accn 0000096021-26-000033). Food distribution sits with the food companies in Consumer Staples; SIC 5140 is mapped to wholesale.
  - `USFD`: sector Consumer Staples. Registered under SIC 5140 (Wholesale-Groceries & Related Products), but its 10-K says "we strive to inspire and empower chefs and foodservice operators" (10-K for the year to 2025-12-27, accn 0001665918-26-000008). Foodservice distribution sits in Consumer Staples, as SYY does.
  - `ENB`: sector Utilities. Registered under SIC 4610 (Pipe Lines (No Natural Gas)), but its 10-K says "Enbridge is a leading North American energy infrastructure company" (10-K for the year to 2025-12-31, accn 0001193125-26-049810). Pipelines sit with their peers WMB, KMI, EPD and ET (SIC 4922) in Utilities; SIC 4610 is mapped to transportation.
  - `MPLX`: sector Utilities. Registered under SIC 4610 (Pipe Lines (No Natural Gas)), but its 10-K says "owns and operates midstream energy infrastructure and logistics assets" (10-K for the year to 2025-12-31, accn 0001552000-26-000009). Pipelines sit with their peers WMB, KMI, EPD and ET (SIC 4922) in Utilities, as ENB does.
  - `COIN`: sector Capital Markets. Registered under SIC 6199 (Finance Services), but its 10-K says "we took a major step forward to becoming the Everything Exchange" (10-K for the year to 2025-12-31, accn 0001679788-26-000015). A trading platform sits with HOOD (SIC 6211) and the exchanges (SIC 6200) in Capital Markets, not Banks.
  - `GLD`: kind fund. Registered under SIC 6221 (Commodity Contracts Brokers & Dealers), but its 10-K says "The investment objective of the Trust is for the Shares to reflect the performance of the price of gold bullion" (10-K for the year to 2026-09-30, accn 0001437749-26-038190). A grantor trust holding gold, not an operating company: excluded from the default universe like other funds.
  - `IAU`: kind fund. Registered under SIC 6221 (Commodity Contracts Brokers & Dealers), but its 10-K says "The Trust seeks to reflect generally the performance of the price of gold" (10-K for the year to 2025-12-31, accn 0001437749-26-006055). A grantor trust holding gold, not an operating company: excluded like GLD.
  - `GLDM`: kind fund. Registered under SIC 6221 (Commodity Contracts Brokers & Dealers), but its 10-K says "to reflect the performance of the price of gold bullion, less GLDM’s expenses" (10-K for the year to 2026-09-30, accn 0001437749-26-038191). A trust holding gold, not an operating company: excluded like GLD.
  - `SLV`: kind fund. Registered under SIC 6221 (Commodity Contracts Brokers & Dealers), but its 10-K says "The Trust seeks to reflect generally the performance of the price of silver" (10-K for the year to 2025-12-31, accn 0001437749-26-006059). A grantor trust holding silver, not an operating company: excluded like GLD.
  - `IBIT`: kind fund. Registered under SIC 6221 (Commodity Contracts Brokers & Dealers), but its 10-K says "The Trust seeks to reflect generally the performance of the price of bitcoin" (10-K for the year to 2025-12-31, accn 0001437749-26-006058). A trust holding bitcoin, not an operating company: excluded like GLD.

## Foreign filer limits

- Companies filing 20-F or 40-F reports are in the universe and labelled.
- They often report under IFRS and in a currency other than dollars, and the US listing may be an ADR that represents several (or a fraction of an) ordinary share.
- Until Glint adds currency conversion and ADR ratios, **price-based metrics for foreign filers are n/m** (`FOREIGN_PRICE_BASIS`). The exception is a filer that reports in dollars and lists its ordinary shares directly (for example Canadian 40-F filers).
- Fundamentals-only metrics (margins, growth, returns, balance-sheet health) are computed as usual. IFRS and US GAAP define some items differently, so compare them with care.
- Most foreign filers therefore have no market cap, so a screen with a market-cap bound or a price-based filter leaves them out.

## Survivorship and look-ahead

- Glint has **no backtests** and never says what a screen "would have returned".
- An honest backtest needs three things Glint doesn't have yet: fundamentals as they were known on each past date (point in time), the companies that have since been delisted, and those delisted companies' prices.
- **Survivorship bias:** today's universe holds only companies that still exist. Testing a screen on it leaves out the failures, which makes most screens look better than they were.
- **Look-ahead bias:** today's numbers include restatements and filings made after the dates being tested.
- Glint archives every build's metrics from day one, so a point-in-time history builds up over time.

## Presets

The 12 presets are starting points, not recommendations. Each one states its source (a book, paper or common heuristic), what it looks for and what it misses. Where Glint's version differs from the source, the preset says so. Thresholds were set so each preset returns a workable list on the current data, and every change is logged with before and after counts in `docs/decisions/WT-10.md`. No preset claims any returns.

---

**Educational tool. Not investment advice.** Glint shows what the filings say and how its numbers are built. What to do with them is up to you.
