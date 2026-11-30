# The Plain-Language Guide to Our Project

*Companion to `docs/01_MASTER_DOCUMENT.md`. Same project, simpler words.*

This guide explains **what** we're building, **why**, and **how every piece works**, in everyday language. Technical terms are kept, because you'll need them in code, in the deck and when judges ask questions, but each one comes with a plain explanation. Boxes marked **🧒 Like you're 10** explain the hardest ideas with a kid-level example.

If something here and the master document ever disagree, the master document wins. Then tell the team so we can fix this one.

---

## Contents
1. [The whole project in 60 seconds](#1-the-whole-project-in-60-seconds)
2. [The hackathon and its rules, simply](#2-the-hackathon-and-its-rules-simply)
3. [Who Kaya is and what they need](#3-who-kaya-is-and-what-they-need)
4. [The problem, with a story](#4-the-problem-with-a-story)
5. [Our solution: six specialists and one big question](#5-our-solution-six-specialists-and-one-big-question)
6. [The shared data format: why everyone speaks the same language](#6-the-shared-data-format-why-everyone-speaks-the-same-language)
7. [Each specialist explained](#7-each-specialist-explained)
8. [The safety rules: sources, confidence, no making things up](#8-the-safety-rules-sources-confidence-no-making-things-up)
9. [Our data: why we build a fake world, and how we keep it honest](#9-our-data-why-we-build-a-fake-world-and-how-we-keep-it-honest)
10. [How we prove it works (evaluations)](#10-how-we-prove-it-works-evaluations)
11. [The dashboard](#11-the-dashboard)
12. [How Amber connects to us (MCP)](#12-how-amber-connects-to-us-mcp)
13. [The tools we use](#13-the-tools-we-use)
14. [The plan, day by day](#14-the-plan-day-by-day)
15. [Who does what](#15-who-does-what)
16. [The video and the deck](#16-the-video-and-the-deck)
17. [What could go wrong](#17-what-could-go-wrong)
18. [Mini-dictionary](#18-mini-dictionary)

---

## 1. The whole project in 60 seconds

**The world.** Big tech companies are building huge **data centers**: warehouses full of computers. A data center earns nothing until the day its power is switched on. That day is called the **energization date**. Every day it's late can cost hundreds of thousands to over a million dollars.

**The catch.** Turning on the power needs giant pieces of electrical equipment: **switchgear** (big electrical switch cabinets), **transformers** (change voltage), **generators** (backup power), **UPS** (battery backup), **chillers** (cooling). These take **months or even years** to build. They're called **long-lead items** because you have to order them long before you need them.

**The problem.** Vendors (the companies building the equipment) send dates like "it will ship March 3." Everyone writes March 3 in a spreadsheet as if it were a fact. But some vendors are always late, some are honest, and some items from the same factory get delayed together. Nobody combines all of this into one clear answer to the question:

> "What's the real chance we switch the power on in time, how much money is at risk, which equipment is causing it, and what should we do about it today?"

**Our answer.** We build six small expert AI "specialists" that work together. They:
1. read vendor emails and call notes, and pull out the promised dates (with proof);
2. learn how trustworthy each vendor's promises are;
3. predict realistic delivery ranges, not single dates;
4. simulate the whole project thousands of times to get the real chance of being on time;
5. say which items own the risk, in dollars;
6. recommend what to buy (like faster shipping) and whom to call today, and always ask a human before spending money.

**One sentence for judges:** *"Kaya already hears every vendor promise. We tell Amber which ones to believe, what they cost, and what to do next."*

---

## 2. The hackathon and its rules, simply

- **Who's running it:** Kaya AI, a startup that builds AI for construction supply chains.
- **What we enter:** **Track 03, Vertical Agents**. "Vertical" means *deep in one area*. We build a **suite** (a team) of specialist agents that Kaya's main AI, **Amber**, can call.
- **Division:** Students (ranked separately from professionals).
- **Deadline:** Sunday 6 December 2026. **What we hand in:** code repo + README, a video of at most 5 minutes, a deck of 8–10 slides, team names and colleges.

**The rules, translated:**

| Rule (official words, shortened) | What it really means for us |
|---|---|
| "Callable by another agent, e.g. MCP server" | Amber must be able to "plug in" to each specialist. MCP is the plug (see §12). |
| "Structured input/output, not only free text" | Our answers are **JSON**, neat labelled boxes of data, not paragraphs. |
| "Show its sources for every answer" | Every number must say *where it came from*: which email, which line, which website. |
| "Confidence score; hand to a person when unsure" | Every answer says how sure it is (0 to 1). If it's not sure enough, it says "a human should check this." |
| "Never make things up" | No fake company names that look real, no fake model numbers, no fake citations. Our pretend data is clearly labelled pretend. |
| "No built-in answers" | We can't pre-record results. The system must work on brand-new inputs it has never seen. |
| "Shared data formats" | All six specialists use the same "language" so one's output plugs straight into the next. |
| "README, models, cost, response time" | Simple setup instructions, and we say which AI model we use, how much a run costs and how long it takes. |

**What the judges want beyond the rules** (the "Go deeper than an API call" section):
- **Memory over days**, surviving restarts
- **Real tool use** with every step logged
- **Multimodal** (speech, photos)
- **Document understanding**
- **Honest forecast ranges**
- **Linking records** across messy systems

We hit most of these, and *honest ranges* is the centre of our product.

---

## 3. Who Kaya is and what they need

**Kaya in one breath:** a US startup (Columbus, Ohio) that helps builders **plan, buy and track long-lead equipment for data centers**. Their AI agent is called **Amber**. Big construction firms like **Suffolk** and **Turner** use them.

**What Kaya already has** (from their own website):
- **Amber** answers questions about the project and "flags risk before it becomes a delay."
- **Voice Agent** phones suppliers to get updates: "so your team stops chasing."
- **OFCI Command Center** gives one view of all **owner-furnished equipment** (equipment the owner buys and the builder installs).
- **Atlas** shows equipment and lead times in 3D, including **order-by dates** (the last day you can order something and still get it on time).
- **Bid leveling** compares vendor quotes.
- **Results they brag about:** Turner found late deliveries **2–4 weeks earlier**; Suffolk built logs 10× faster.

**What's missing (our opportunity):**

| Kaya does this… | …but doesn't show this | We add |
|---|---|---|
| Collects vendor promises (calls, emails) | How much to **believe** each promise | A trust score per vendor (Promise Integrity Score) |
| Flags late items | What a late item **costs** for the power-on date | Chance of being on time, plus $ at risk |
| "Risk prediction" | **Proof** that its predictions are honest | Calibration (see §7.2) with plots |
| Shows the cheapest and fastest bids side by side | **Which one to pick** | Price + expected delay cost |
| Chases suppliers | **Whom** to chase first | A call list ranked by usefulness |
| Flags problems | **What to do**, within a budget | A recovery plan for a human to approve |

> **🧒 Like you're 10:** Kaya is like a school office that phones every parent to ask, "Will your kid's permission slip be in by Friday?" They're great at *asking*. But they don't know that Parent A *always* says "Friday" and delivers Monday, while Parent B is always exactly on time. And they don't know which missing slip actually stops the whole school trip. We build the brain that remembers who's reliable and figures out which slips really matter.

**Why our idea fits Kaya's own words:**
- Their CEO studied **industrial engineering** (the field of optimization and planning maths), and their CTO built **Amazon's Product Graph** (a giant web of connected data). A maths model over a dependency graph speaks both their languages.
- Their co-founder said: *"Project managers often miss the dependencies between fabrication, shipping and the submittal approval process."* We model exactly those dependencies.
- Their website says risk prediction should *"improve with every project."* Our vendor-trust model literally learns from every project.

---

## 4. The problem, with a story

Imagine **Hall A** of a data center needs power by **1 September**.

- **Transformer TX-A-01** (from Vendor-C) is promised to ship **10 June**.
- **Switchgear SG-A-01** (Vendor-A) is promised for **20 May**.
- **Generators** (Vendor-F) are promised for **1 July**.
- After delivery: installation, then several rounds of testing (**commissioning**), then power on.

The usual spreadsheet says: "All dates OK → green." But:
1. **Vendor-C has been late on 9 of its last 11 promises**, by about 18% of the time it promised. A promise made 100 days ahead lands about 18 days late.
2. Vendor-C's transformer and another item come from **the same factory**. If the factory has a problem, both slip *together*.
3. The generators are late on paper, but **they aren't on the path that decides 1 September**: there's slack.

So the real picture: maybe only a **45% chance** of being on time, the transformer owns most of the risk, and chasing the generators would be wasted effort.

**Why people miss this:**
- They treat a promise like a fact.
- They look at each item alone, not at how items combine.
- They ignore that items can fail together.
- They chase whatever is *latest*, not whatever *matters most*.
- They have no way to compare fixes by cost.

---

## 5. Our solution: six specialists and one big question

### 5.1 The big question (our formula, in words)
Everything we build answers one question:

> **"Given everything we know right now, which actions should we take so that the expected cost of being late, plus the money we spend on fixes, is as small as possible, without going over budget and always with a human approving the spending?"**

In maths (you'll see this in the deck):
```
minimize   E[ delay cost ]  +  cost of actions        subject to   spending ≤ budget
where      delay cost = (cost per day) × (days late, or 0 if on time)
```
- `E[...]` means **expected value**, the average over all the futures that could happen.

> **🧒 Like you're 10:** You're planning a birthday party for Saturday. You need a cake, balloons and a magician. Each might arrive late. "Expected cost" is like asking: if we imagine this weekend happening 10,000 different ways, how sad are we *on average* because something was late? Then you decide whether paying $10 for express cake delivery makes you less sad on average than it costs.

### 5.2 The six specialists (the team)

| # | Name | Its job in one line | Kid version |
|---|---|---|---|
| S1 | **Evidence Extractor** | Reads emails and call notes, pulls out promised dates *with the exact quote* | The note-taker who writes down exactly what each parent said, word for word |
| S2 | **Lead-Time Forecaster** | Predicts realistic delivery *ranges* from history | The person who knows "permission slips usually take 3–7 days" |
| S3 | **Promise Reliability Scorer** | Learns how trustworthy each vendor's promises are | The person who remembers "Parent A always says Friday and means Monday" |
| S4 | **Energization Risk Simulator** | Plays out the whole project 10,000 times to get the real chance of on-time power | Imagining the party 10,000 ways to see how often everything's ready |
| S5 | **Recovery & Chase Planner** | Picks the best fixes within budget and whom to call today | Deciding to pay for express cake delivery, and to call the magician, not the balloon shop |
| S6 | **Risk-Adjusted Award** | Picks the best bid using price *plus* expected lateness cost | Choosing the cheaper bakery only if it's not the one that's always late |

### 5.3 How they pass work along (the pipeline)
```
email arrives → S1 pulls out the promise → S3 says "this vendor is usually 18% late"
→ S2 says "items like this usually take 40–60 weeks" → the two views are blended
→ S4 simulates the whole project → "45% chance on time, $3.1M at risk, transformer is the big one"
→ S5 says "air-freight the transformer ($85k) and call Vendor-C about the factory test"
→ a human clicks Approve → everything recalculates
```
Every step is written into an **audit log** (a diary of everything the system did).

---

## 6. The shared data format: why everyone speaks the same language

If S1 wrote dates as "June 10th" and S4 expected "2027-06-10", nothing would connect. So we define a **schema**: an agreed shape for every piece of data. We write it in **Pydantic** (a Python library that checks data has the right shape) and export it as **JSON Schema** (the same shapes, readable by any program).

**The most important shapes:**
- **Item:** one piece of equipment, e.g. `SG-B-02`, a "480V 4000A switchboard" for Hall B, from Vendor-A, needed on site by a date (**ROJ**, "required on jobsite").
- **Stage:** every item moves through the same steps:
  1. `SUBMITTAL_PREP` (vendor prepares drawings);
  2. `SUBMITTAL_REVIEW` (engineers approve);
  3. `RELEASE` (go-ahead to build);
  4. `FABRICATION` (factory builds it; the longest part);
  5. `FAT` (**factory acceptance test**: the buyer watches it being tested at the factory);
  6. `SHIPPING`;
  7. `ON_SITE` (arrived).
- **Distribution:** instead of one date, a *range* with numbers like **P10, P50, P80, P90**.
  - **P50** = "half the time it's earlier than this, half the time later" (the middle).
  - **P80** = "80% of the time it's done by this date."
- **PromiseEvent:** "Vendor-C said on 2 Dec that TX-A-01 will ship on 10 June," plus the exact quote and where it is in the email.
- **Provenance:** where a fact came from.
- **Confidence:** how sure we are, with how we computed it.
- **Envelope:** the standard wrapper every answer comes in: the result plus confidence, sources, "needs a human?", timing and cost.

> **🧒 Like you're 10:** It's like every kid in class using the same worksheet template. If everyone writes their name in the top-left box and their answer in the big box, the teacher can grade the whole class quickly. If everyone wrote wherever they liked, chaos.

---

## 7. Each specialist explained

### 7.1 S1, Evidence Extractor (the careful note-taker)

**What goes in:** vendor emails, phone-call transcripts, letters, plus our list of items and purchase orders (POs).
**What comes out:** promise events, each with the exact quote, the date, which item it's about, and a confidence.

**How it works:**
1. **Pre-pass (no AI):** find obvious things with patterns (**regex**): item tags like `SG-B-02`, PO numbers like `PO-4471`, things that look like dates.
2. **AI reading:** we ask Claude (an LLM, a large language model) to pull out only *explicit* promises, copying the exact words. We use **structured output**: the AI must fill in our exact data shape, so we don't get a chatty paragraph back.
3. **Quote check (anti-hallucination):** we check *with code* that the quote really appears in the email. If not, we throw it away. (**Hallucination** = when an AI confidently makes something up.)
4. **Date handling:** some dates are **explicit** ("March 3"), some **relative** ("three weeks from Monday"), some **vague** ("end of next month"). We convert them to real dates and record which kind it was, because vague dates get lower confidence.
5. **Record linking:** emails rarely use our tag. They say "the big board for Hall B." We score each possible item using:
   - exact tag matches;
   - PO numbers;
   - **fuzzy matching** (how similar the words are, even if not identical);
   - which vendor sent it;
   - which hall is mentioned.

   If two items score about the same, we ask a human.
6. **Conflicts:** if two emails give different dates for the same thing, we keep both and flag the **conflict**.

**Confidence:** we multiply three things: how clear the date was, whether the quote matched exactly, and how sure the link is. Below 0.6 → a human checks.

**Example:**
> Email: *"Hi team, quick update on the 2500 kVA unit for Hall A. Our shop now expects to ship three weeks from Monday (Dec 7)."*

→ item `TX-A-01` (fuzzy match on "2500 kVA" and "Hall A", vendor match), stage `SHIPPING`, date resolved to **28 Dec**, resolution `RELATIVE_RESOLVED`, quote verified, confidence 0.85 × 1.0 × 0.92 ≈ **0.78**.

### 7.2 S2, Lead-Time Forecaster (the experienced old-timer)

**What it does:** for any item and stage, says "this usually takes between X and Y days," based on **history** (past orders), and explains *why*.

**How it works:**
1. **Log-linear model:** we predict the *logarithm* of the duration. Why log? Because delays **multiply**: "custom design makes it 30% longer" is a multiplier, and logs turn multipliers into additions, which simple models handle well. It also makes the predictions **lognormal**: most deliveries near typical, a few very late, never negative. That matches reality.
2. **Features** (the things that change lead time): category (transformer vs switchgear), custom vs standard design, voltage class, size rating, quantity, and the manufacturer.
3. **Partial pooling for manufacturers:** if a manufacturer has only 2 past orders, we don't fully trust its average. We pull it toward the overall average. With 50 orders, we trust its own average much more.

   > **🧒 Like you're 10:** A new kid scores 100% on one spelling test. Do you think they're a genius? Maybe, but one test isn't much. You'd guess "probably good, but let's see more tests." Partial pooling is that common sense, done with maths.

4. **Calibration with conformal prediction:** a forecast range is only useful if it's **honest**. If we say "80% sure it's between 40 and 60 weeks," it should be true about 80% of the time.
   - **Conformal prediction** checks our model on held-back past data, sees how wrong it usually is, and **widens or shifts the ranges** just enough that the promised percentage really holds.
   - It even comes with a mathematical guarantee (under mild conditions).
   - We do it **per category** ("Mondrian" conformal: each category gets its own adjustment).

   > **🧒 Like you're 10:** A weather forecaster who says "80% chance of rain" should see rain on about 8 of every 10 such days. If it only rains on 5 of 10, they're overconfident. Conformal prediction is like checking their old forecasts and saying, "you need to be a bit less sure", then fixing it.

5. **Order-by date:** for items not yet ordered: "to have a 90% chance of arriving by the required date, order by **14 February**." We compute the 90th percentile of the total chain time and subtract it from the required date.
6. **Drivers:** we list the reasons, e.g. "baseline 44 weeks (source: …), custom design +34%, this manufacturer +12% (from 12 past orders)."

**Confidence:** lower when there's little history, when calibration was imperfect, or when the item is unlike anything seen before (**out-of-distribution**, which needs a human).

### 7.3 S3, Promise Reliability Scorer (the one who remembers who's always late)
This is our most original specialist.

**The key idea: a vendor's promise is a forecast.** Forecasting theory has a beautiful idea called the **martingale model of forecast evolution (MMFE)**: if a forecaster is honest and well-informed, their *changes* to the forecast should be **unpredictable**. Sometimes earlier, sometimes later, no pattern. If a vendor's dates *keep slipping later*, update after update, that's a pattern, which means they're **biased**.

> **🧒 Like you're 10:** Your friend says "I'll be there in 5 minutes." Five minutes later: "5 more minutes." Then "5 more minutes." You quickly learn this friend's "5 minutes" means 20. An honest friend's updates go both ways: sometimes "actually I'm early!" That's the martingale idea: honest updates don't all lean one way.

**What we measure for each vendor:**
- **Horizon (h):** how far ahead the promise was made, e.g. 100 days.
- **Slip (e):** how late it actually was, e.g. +18 days.
- **Bias (b):** slip as a fraction of horizon, here 18/100 = **0.18**, "18% optimistic."
- **Noise (σ):** how much it varies around that bias. We assume the noise grows with the square root of the horizon, which is how random walks behave: promises made far ahead are wobblier.

**Bayesian updating:** start with a reasonable belief (the average bias for that equipment category), then update a little with every resolved promise.
- We use a **conjugate prior** (a "Normal-Inverse-Gamma"), which is just a maths trick that makes the update an exact, instant formula instead of a slow computation.
- New vendors with little history stay close to the category average (**partial pooling** again).

> **🧒 Like you're 10:** You don't know a new classmate. You assume they're "average" at being on time. Each time they're late or early, you adjust your opinion a bit. After 10 times, your opinion is mostly about *them*, not the average kid.

**Promise Integrity Score (PIS):** *the probability that a vendor's promises are honest within ±5%.* For example, PIS = 0.12 means "only a 12% chance this vendor's dates are trustworthy." Labels:
- **RELIABLE**
- **OPTIMISTIC** (usually late)
- **PADDED** (usually early: they add safety margin)
- **UNCERTAIN**
- **INSUFFICIENT_DATA**

**Revision momentum:** "after one slip, 82% of Vendor-C's next updates slip again." That's the martingale test in plain English.

**Turning a live promise into a range:** "Vendor-C says 10 June; given its history, the real date is probably 18–30 June (P10–P90), most likely 24 June."

**Blending inside and outside views (reference class forecasting):**
- **Inside view:** what *this vendor* says, corrected for its habits (from S3).
- **Outside view:** what *items like this* usually take (from S2).
- We blend them, giving more weight to whichever is more certain. The blend averages the two forecasts *percentile by percentile* (**quantile averaging**), which keeps the lopsided "long tail of lateness" shape.
- **If they strongly disagree** (more than 2 standard deviations apart), we flag it: "the vendor's promise doesn't match how long such items take." Above 3, a human must look. This is how our suite **catches specialists disagreeing** instead of hiding it.

> **🧒 Like you're 10:** Your friend says the homework takes "10 minutes." But you know homework like this usually takes everyone 40 minutes. Smart guess: somewhere in between, closer to whichever you trust more. And if they're *wildly* different, you should ask someone.

### 7.4 S4, Energization Risk Simulator (imagining the future 10,000 times)

**Monte Carlo simulation:** we can't know the future, so we **imagine it many times**. In each imagined future (a **scenario**), every item gets a random but realistic duration (from its range). We compute when power turns on, and repeat 10,000 times. Then we count:
- **P(on time)**: in what fraction of futures did power turn on by the target date?
- **P50 / P80 / P90 dates** for power-on.
- **Expected delay cost**: average cost of lateness across all futures.
- **CVaR90**: the average cost in the *worst 10%* of futures, how bad "bad" is.

> **🧒 Like you're 10:** Want to know your chance of rolling at least 10 with two dice? Roll them 10,000 times and count. That's Monte Carlo. We do it with the whole project instead of dice.

**The dependency graph:** the project is a chain of things that must happen in order:
- equipment arrives → installed → tested at levels L2 → L3 → L4 → L5 (**IST**, integrated systems test, everything tested together) → power on.
- Power can't turn on until the **slowest necessary chain** finishes. That slowest chain is the **critical path**. For each scenario we compute "finish = max(things before it) + its own time," step by step. That's the **forward pass**.

**Correlated shocks (the copula):** items from the same factory, or needing the same scarce material (like special transformer steel or copper), tend to be late **together**. If we pretend they're independent, we underestimate bad outcomes.
- A **Gaussian copula** adds a shared random "bad luck" ingredient to items that share a factory, material or shipping route, while each item keeps its own normal range.
- The dashboard has a toggle to compare "independent" vs "correlated" so you can see the risk grow.

> **🧒 Like you're 10:** If three of your friends all ride the same school bus, and the bus is late, *all three* are late together. Treating them as three separate chances of being late would fool you into thinking "surely at least two will make it."

**Who owns the risk (Shapley values):** we want to split the total "$ at risk" fairly among items, so that the shares **add up exactly**.
- The **Shapley value** (from game theory, Nobel-prize-winning maths) does this. It asks, for each item: *on average, over every possible order in which we might "fix" items to their planned dates, how much risk disappears when this item gets fixed?*
- We estimate it by trying random orders (**permutation sampling**), using the same random futures for every comparison (**common random numbers**, which keeps the comparison fair and less noisy).

> **🧒 Like you're 10:** Three friends share a taxi. Alex lives close, Sam a bit further, Jo far away. How should they split the fare fairly? Shapley says: imagine every order they could get dropped off in, see how much extra each person adds to the fare each time, and average it. Everyone pays their fair share, and the shares add up to the total fare exactly.

**Why not just "criticality index"?** The traditional measure counts *how often* an item is on the critical path. But a tiny 1-day task can be on the critical path 100% of the time and still cost almost nothing. Shapley measures *how much money* each item is responsible for. Our dashboard shows both side by side, so the difference is obvious.

**Example output:** "P(on time) = 45%. P80 power-on = 19 Sept (target 1 Sept). Expected delay cost $7.4M. TX-A-01 owns $3.1M, SG-B-02 $1.2M, … The busway is on the critical path 100% of the time but owns only $40k."

### 7.5 S5, Recovery & Chase Planner (what to do and whom to call)

**Part A: which fixes to buy.** The fixes come **only from real offers in our data**, never invented:
- **Expedite:** pay the factory to rush; it might not fully work, so it has a success probability.
- **Air freight:** ship by plane instead of sea or road.
- **Alternate source:** buy from another vendor that has a real quote in our data. This can't be undone (**irreversible**), so a human must approve.
- **Resequence:** change the installation order.
- **Temporary power:** rent generators to bridge a gap.

**Greedy method:** try every fix, pick the one that saves the most (expected savings minus its price), add it, repeat until nothing is worth it or the budget runs out. Simple and fast.

**MILP (mixed-integer linear program) with SAA (sample average approximation):**
- Greedy can miss combos. For example, two parallel paths might both need fixing, and fixing just one does nothing.
- So we also write the problem as a **MILP**: an exact optimization where each fix is a yes/no switch, and the solver (HiGHS) finds the best combination over 300 sampled futures (that's the "sample average" part).

> **🧒 Like you're 10:** You have $20 for a school-fair game. Greedy = always buy the best-value item first. MILP = a super-smart friend who checks every combination and notices that buying two specific cheaper items together beats any single expensive one.

**Optimizer's curse:** if you choose the "best" plan using some random futures, it will look a bit better than it really is, because it got lucky on those futures. So we **re-test the chosen plan on fresh futures** it has never seen and report the honest number. We also report **P(beats runner-up)**: in what fraction of fresh futures our plan beats the second-best plan. If it's a close call (< 65%), we say so.

**Human approval:** any fix that costs money or can't be undone waits for a human to click **Approve**. Clicking twice doesn't buy it twice (**idempotency**).

**Part B: whom to call (expected value of information, EVOI).**
- Calls take time, and Kaya's voice agent can only make so many. So which questions are worth asking? **EVOI** answers: *a question is worth asking only if the answer could change what we do.*
- For each possible call, we imagine the possible answers, re-plan for each, and see how much better our decisions get on average. That improvement is the EVOI, in dollars.

> **🧒 Like you're 10:** Before a picnic, should you check the weather? Only if the answer could change your plan. If you're having the picnic indoors anyway, checking is useless. If rain would make you move it inside, checking is valuable. A late item that can't change any decision isn't worth a call, even though it's late.

**Example:** "Call Vendor-C today to confirm the factory-test date for TX-A-01 (EVOI $410k): its answer decides whether air freight is worth it. Don't bother calling Vendor-F about the generators (EVOI ≈ $0): they're late, but there's enough slack."

### 7.6 S6, Risk-Adjusted Award (picking the bid that's really cheapest)
Kaya's own website shows "the cheapest bid and the fastest bid side by side." We pick between them:
```
total risk-adjusted cost = bid price + expected delay cost (+ optional extra weight on the worst cases)
```
For each bid, we take the vendor's quoted date, correct it with that vendor's reliability (S3), blend it with typical lead times (S2), simulate the project (S4), and add the expected delay cost to the price.

**Example:** "Vendor-B is $180k cheaper, but its promises have run 22% late across 12 past orders. That raises expected delay cost by $1.2M, so Vendor-D is $1.02M better overall (81% chance it's the better choice)."

---

## 8. The safety rules: sources, confidence, no making things up

1. **Provenance on everything.** Every number points to its source: an email line, a data row, a website, or "calculated by model X with seed Y." Code refuses to create an answer without a source.
2. **Confidence from measurements, not vibes.** We never ask the AI "how confident are you?" We compute confidence from things we can measure: how much data, how well-calibrated, how close the call is.
3. **Hand-off to humans.** Low confidence, conflicts, ambiguous links and any spending go to a **review queue** for a person.
4. **No fabrication:**
   - pretend vendors are named like "Vendor-C (synthetic)";
   - equipment is described generically ("480V 4000A switchboard"), with no model numbers;
   - real-world numbers only from real, cited, human-checked sources;
   - the extractor throws away any quote it can't find in the source;
   - the planner only picks from offers that exist in the data.
5. **No built-in answers.** Nothing is pre-recorded. The demo runs live on a freshly generated project.
6. **Memory and restarts.** Everything is saved in a small database (**SQLite**). If the program is killed, it picks up where it left off without repeating actions.
7. **Audit log.** A diary of every tool call: what, when, inputs, outputs, how long, cost.

---

## 9. Our data: why we build a fake world, and how we keep it honest

**Why fake (synthetic)?** Real vendor-promise histories are confidential, and the rules forbid confidential data. So we build a **world generator**: a program that creates realistic pretend projects, vendors, emails and futures.

**How we keep it honest:**
- **Real anchors:** typical lead times come from **real public sources**. For example, industry reports (Wood Mackenzie, as reported by POWER magazine) give roughly 44 weeks for switchgear and about 128 weeks for power transformers in 2025. Each number is copied with its URL and quote, and **a human checks it**. Anything we can't verify is labelled an **assumption**.
- **Hidden truth:** the generator knows each vendor's *true* bias and each item's *true* future, and keeps them in a locked `_truth/` folder. Our specialists are **not allowed** to read it (the code blocks it). Only the evaluation code peeks, to grade us.
- **Fresh worlds:** each random **seed** gives a new world. We test on seeds we never used while building, so we can't accidentally "memorize."
- **Deliberate imperfection:** some pretend vendors behave in ways our model doesn't assume (they get *more* optimistic as the date approaches). That tests whether we're robust, not just fitting our own assumptions.

> **🧒 Like you're 10:** It's like a teacher writing a practice exam. The teacher has the answer key, locked in a drawer. You (the model) never see the key. After you finish, the teacher grades you. And to make sure you really learned, the teacher writes *new* questions you've never seen.

**What the generator makes:**
- a project with 30–60 long-lead items and a schedule;
- 8–15 vendors with hidden habits;
- 6–12 past projects of history;
- ~40 kinds of email and call templates (explicit, relative and vague dates, threads, conflicts, irrelevant chatter);
- a stream of future events (new emails, deliveries, one tool failure);
- real-looking offers for fixes.

---

## 10. How we prove it works (evaluations)

| Test | Question | How we check | Pass if |
|---|---|---|---|
| **E1 Calibration** | Are our ranges honest? | Do our 80% ranges contain the truth ~80% of the time? Plot it. | Within ±3 percentage points |
| **E2 Bias recovery** | Does S3 learn each vendor's true habit? | Compare learned bias against hidden true bias | Strong correlation (≥ 0.8) |
| **E3 Decision quality** | Do our fixes save money vs. simple rules? | Compare against: do nothing / fix the latest item / fix the "most critical" item | We win on average and in bad cases |
| **E4 Fair split** | Is the Shapley maths right? | Compare with exact calculation on small cases | Matches; shares add up |
| **E5 Calls** | Do we call the right vendors? | EVOI vs "call everyone late" vs random, same number of calls | We win |
| **E6 Extraction** | Does S1 read emails correctly and never invent quotes? | Compare with the answer key | High accuracy; **0 invented quotes** |
| **E7 Speed and cost** | How fast and cheap? | Time each tool; count AI tokens and $ | Reported in README |
| **E8 Restarts** | Does it survive being killed? | Kill mid-run, restart, compare | Identical results, no duplicates |

These plots and numbers are our **proof slides**. Judges trust evidence more than claims.

---

## 11. The dashboard

A web app (React) that shows the numbers clearly. **Always ranges and probabilities, never just "green/red"**, and every number has a little source icon.

1. **Energization:** the big picture. Chance of on-time power, P50/P80 dates, $ at risk, a chart of possible power-on dates against the target, and a **time slider** to watch it change as simulated days pass.
2. **Risk owners:** bar chart of $ owned per item (Shapley) next to the old "critical %" bars.
3. **Item page:**
   - a timeline of the item's stages with uncertainty bands;
   - the **promise drift chart**: each promised date plotted against when it was made. If the dots keep climbing, the vendor keeps slipping;
   - the actual emails, with quotes highlighted.
4. **Vendors:** trust cards with Integrity Score, label and a one-line explanation.
5. **Recovery:** proposed fixes with cost, days gained and $ saved, plus **Approve/Reject** buttons.
6. **Chase list:** today's best calls, and "late but not worth calling."
7. **Award:** bids compared on total risk-adjusted cost.
8. **Review & Audit:** things waiting for a human, plus the full diary of actions.

---

## 12. How Amber connects to us (MCP)

**MCP (Model Context Protocol)** is a standard way for AI agents to use outside tools. Think of it as a **USB port for AI**: any agent that speaks MCP can plug into any MCP server and use its tools.
- Each of our six specialists is its own **MCP server**, so Amber can call just the expert it needs.
- We also run one combined "suite" server.
- **Transports** (how the plug connects):
  - **stdio** for local apps like Claude Desktop or Claude Code;
  - **Streamable HTTP** for remote agents like Amber.

**In the demo,** we connect Claude Desktop (playing the role of Amber) to our suite and ask, "What's our chance of powering Hall A on time, what's driving the risk, and what should I do?" You'll see Claude call our tools and answer with sources.

> **🧒 Like you're 10:** MCP is like a universal remote. Any TV that understands the remote can be controlled by it. Amber is the remote, and our specialists are TVs that understand it.

---

## 13. The tools we use

- **Python** (main language) with **uv** (installs everything with one command and remembers exact versions).
- **Pydantic** (checks data shapes), **numpy / scipy / pandas** (maths and data), **scikit-learn** (simple models), **HiGHS** (optimization solver for the MILP).
- **rapidfuzz** (fuzzy text matching), **dateparser** (turns "next Friday" into a date).
- **Anthropic SDK** to call **Claude** (only in S1). Default model `claude-opus-5-5`; a cheaper `claude-haiku-5-5` is an option if we decide cost matters more.
- **MCP Python SDK** (to build the MCP servers), **FastAPI** (web API for the dashboard), **SQLite** (small database file).
- **React + Vite + TypeScript + Tailwind + Recharts** for the dashboard.
- **pytest** (tests), **ruff** (code tidiness).

---

## 14. The plan, day by day

| Day | Date | Big goal |
|---|---|---|
| D0 | Sun 29 Nov | Read the docs, set up the repo, check the exact deadline time |
| D1 | Mon 30 Nov | **Freeze the data shapes at noon.** Generator makes a full pretend project. Verify benchmark numbers. |
| D2 | Tue 1 Dec | S1 (reading emails), S2 (ranges), S3 (vendor trust) working |
| D3 | Wed 2 Dec | S4 (simulation) working. **First end-to-end run**: email → … → dashboard shows chance of on-time |
| D4 | Thu 3 Dec | S5 fixes + approvals; restarts; recovery page |
| D5 | Fri 4 Dec | Call list (EVOI), award, Claude-as-Amber demo. **Feature freeze at midnight.** |
| D6 | Sat 5 Dec | Run all tests and evaluations, make plots, build the deck, rehearse the video |
| D7 | Sun 6 Dec | Record the video, final checks, **submit at least 4 hours early** |

**If we fall behind, cut from the bottom:**
1. **Must have:** S1–S4, S5 greedy + approvals, dashboard pages 1–5 and 8, the key evaluations, video, deck.
2. **Should have:** the MILP, the call list, separate servers per specialist, the extra evaluations.
3. **Could have:** the award specialist, the Claude-as-Amber demo (try hard, it's a great moment).
4. **Stretch:** voice recordings, fully offline mode.

---

## 15. Who does what

**Antareep (the maths brain):** builds S2, S3, S4, S5 and S6 maths, the "hidden truth" part of the generator, and evaluations E1–E5. Tips:
- write small hand-checkable tests *first*;
- vectorize (process all 10,000 futures at once with numpy, never in a slow loop);
- double-check every formula against the master document.

**Preeti (the plumbing and agents):** builds the data shapes (with Antareep), the database, the audit log, S1 (the AI email reader), all MCP servers, the pipeline that runs everything in order (with restart support), the web API, the README, and evaluations E6–E8. Tips:
- the AI must fill our exact data shape;
- check every quote with code;
- every "do something" action needs an idempotency key so it never happens twice.

**Muskan (the product and the story):** verifies real-world numbers and finds missing ones, writes the email and call templates, builds the whole dashboard, writes the dataset notes, and leads the deck and video. Tips:
- every number on screen gets a source icon;
- show ranges, not single dates;
- design for a 1080p screen recording;
- pretend names only.

**How we work together:**
- 10:00 daily stand-up (yesterday / today / blockers);
- everyone works on their own branch (`antareep`, `preeti`, `muskan`) and pushes only their own tasks; `master` is untouched until the end;
- 21:00 daily integration (merge teammates' branches into yours, run tests, run the demo);
- at the end, compare the branches part by part and merge the best of each into `master`;
- decisions written in the master document's decision log.

---

## 16. The video and the deck

**Video (5 minutes), the story arc:**
1. Hook: power-on day = money day.
2. Gap: Kaya hears promises but can't weigh them.
3. Baseline: a 52% chance on time.
4. A dramatic email arrives → watch each specialist hand off → chance drops to 31%.
5. Who owns the risk (Shapley vs "critical %").
6. Fix within budget → human approves → back to 68%.
7. Whom to call today.
8. Claude-as-Amber uses our tools.
9. Proof plots.
10. Closing line.

**Deck (10 slides):** title → problem → Kaya's gap → our suite → the one formula → vendor promises as forecasts → risk you can split and act on → proof → built for Amber (rules checklist, cost/latency) → roadmap and team.

---

## 17. What could go wrong

| Worry | What we do about it |
|---|---|
| Judges want more breadth (bid leveling, compliance) | Show how our suite covers award → power-on, and how the trust score feeds vendor vetting |
| A maths bug shows wrong numbers | Exact small-case tests, evaluation plots, careful review |
| "You made the data, of course it fits" | Hidden truth, new seeds, deliberately imperfect vendors, real cited benchmarks; say this openly |
| Shapley or EVOI too slow | Smaller sample sizes, reuse the same random futures, only consider top items |
| The AI misreads an email | Quote check, careful linking, human review queue, measured accuracy |
| Running out of time | First end-to-end run by Day 3, strict cut line, feature freeze Day 5 |
| Deadline time-zone confusion | Check on Day 0, submit hours early |

---

## 18. Mini-dictionary

| Term | Plain meaning |
|---|---|
| **Agent** | An AI program that can use tools and take steps, not just chat |
| **Amber** | Kaya's main AI agent, which will call our specialists |
| **Specialist / vertical agent** | An agent that is an expert at one job |
| **Energization** | The moment permanent power turns on (revenue starts) |
| **Long-lead item** | Equipment that takes months or years to make |
| **Switchgear / switchboard** | Big cabinets of electrical switches and breakers that control power |
| **Transformer** | Changes electricity from high voltage to usable voltage |
| **UPS** | Uninterruptible power supply: batteries that bridge gaps |
| **Chiller** | Big cooling machine |
| **OFCI** | Owner-furnished, contractor-installed: the owner buys it, the builder installs it |
| **GC** | General contractor: the main builder |
| **PO** | Purchase order: the official order to a vendor |
| **Submittal** | Drawings and data the vendor sends for approval before building |
| **FAT** | Factory acceptance test: testing at the factory before shipping |
| **ROJ** | Required on jobsite: the date it must arrive |
| **Commissioning (L1–L5)** | Rounds of testing, from factory test (L1) to whole-system test (L5, IST) |
| **Critical path** | The slowest chain of steps that decides the finish date |
| **Slack** | How much an item can slip without delaying the finish |
| **Distribution / range** | All possible values and how likely each is |
| **P50 / P80 / P90** | The date by which it's done 50% / 80% / 90% of the time |
| **Lognormal** | A lopsided range: usually near typical, sometimes very late, never negative |
| **Monte Carlo** | Imagine many random futures and count what happens |
| **Scenario** | One imagined future |
| **Expected value (E[…])** | The average over all imagined futures |
| **CVaR90** | The average cost in the worst 10% of futures |
| **Calibration** | When "80% sure" really means right 80% of the time |
| **Conformal prediction** | A method that fixes ranges so their promised accuracy really holds |
| **Bayesian updating** | Start with a belief, adjust it with each new piece of evidence |
| **Prior / posterior** | Belief before / after seeing the evidence |
| **Conjugate prior** | A maths shortcut that makes Bayesian updates instant and exact |
| **Partial pooling** | Trust small samples less; pull them toward the group average |
| **Martingale** | A forecast whose updates have no predictable direction, i.e. honest |
| **MMFE** | Martingale model of forecast evolution: the theory behind our vendor-honesty test |
| **Bias (vendor)** | How late a vendor typically is, as a fraction of the time ahead it promised |
| **Promise Integrity Score** | Our probability that a vendor's dates are honest within ±5% |
| **Reference class forecasting** | Predicting by looking at how similar past cases turned out (the "outside view") |
| **Inside / outside view** | This case's own story / what usually happens to cases like it |
| **Quantile averaging** | Blending two forecasts percentile by percentile |
| **Copula** | A tool to make things "fail together" while each keeps its own range |
| **Correlated shock** | Shared bad luck (same factory, same scarce material) |
| **Criticality index** | How often an item is on the critical path |
| **Shapley value** | The fair way to split a total so the shares add up exactly |
| **Common random numbers** | Comparing options on the same imagined futures, for a fair comparison |
| **Greedy algorithm** | Always take the best next step |
| **MILP** | Exact optimization with yes/no choices |
| **SAA** | Optimizing over a sample of imagined futures |
| **Optimizer's curse** | The chosen "best" plan looks better than it really is; fix by retesting on fresh futures |
| **EVOI** | How much a question's answer is expected to improve our decisions, in dollars |
| **LLM** | Large language model (like Claude): AI that reads and writes text |
| **Structured output** | Making the AI fill in an exact data form, not free text |
| **Hallucination** | AI confidently making something up |
| **Regex** | A pattern for finding text (like all tags shaped "SG-B-02") |
| **Fuzzy matching** | Matching text that's similar but not identical |
| **Record linking** | Figuring out that "the big board for Hall B" means item SG-B-02 |
| **MCP** | Model Context Protocol: the "USB port" that lets AI agents use tools |
| **MCP server / tool** | A program offering tools to agents / one function an agent can call |
| **JSON / JSON Schema** | A neat labelled-data format / the official description of its shape |
| **Pydantic** | Python library that checks data has the right shape |
| **Provenance** | Where a fact came from |
| **Confidence score** | How sure an answer is (0 to 1), computed from measurements |
| **Idempotency** | Doing something twice has the same effect as doing it once |
| **Audit log** | A diary of everything the system did |
| **Seed** | The starting number for randomness; same seed = same "random" results |
| **Synthetic data** | Realistic pretend data we generate ourselves |
| **Held-out data** | Data kept aside and never used for building, only for testing |
