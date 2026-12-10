# Evidence Checklist

Retain evidence throughout the project to support the [customer brief](customer-brief.md), [technical constraints](technical-constraints.md), [ways of working](ways-of-working.md) and [project milestones](calendar.md).

Equivalent formats are welcome. Link to existing work where possible; one artefact can cover several items.

Evidence informs your individual readiness profile for final POD placement across Discovery, Product, Engineering, Agile and professional behaviour, and Individual understanding. There are no weighted marks or team pass/fail results. Tutors consider your contribution, understanding and progress alongside shared work to identify strengths and preparation or support needs; team delivery problems do not automatically determine individual readiness. You need not build every component, but must explain the overall solution and your own work. Descriptors and review arrangements will be shared before use, and tutors will discuss your profile with you.

## Discovery and scope

- [ ] **Discovery proposal:** slides or notes from the [discovery review](discovery-review.md), including data investigation outputs, a proposed architecture and links to the initial MVP, backlog, risks and dependencies.
- [ ] **Scope and decisions:** dated review notes or Jira records stating what sponsors agreed, feedback received, follow-up actions and reasons for scope changes.

## Product and analysis

- [ ] **Working solution:** runnable code, SQL and configuration templates in the shared repository, plus a demonstration of source data passing through processing and PostgreSQL to usable product results.
- [ ] **Data sources and quality:** dataset sources and versions or download dates; tables or query results showing date and location coverage, record counts and quality issues. Record treatments, counts of changed or removed records, and effects on the analysis.
- [ ] **Analysis and findings:** tables or charts comparing price changes across locations and property types, with transaction counts, limitations and links to supporting queries or code. Show one inflation-adjustment calculation step by step using the original price and inflation figures, and compare the expected result with your code's output.
- [ ] **AI exploration:** experiment outputs or research notes with source references, stating the question investigated and supporting a recommendation on value, limitations and feasibility. A completed AI feature is optional.

## Engineering and reproducibility

- [ ] **Design records:** a diagram or written walkthrough of the final architecture, a database schema or relationship diagram, and decision notes explaining key engineering and security choices.
- [ ] **Tests and results:** a small set of automated checks with known expected results for key calculations and data-cleaning rules, including missing or invalid inputs. Save test code and pass/fail output. Record a manual check from source through database to product, including expected and actual results, failures and untested behaviour.
- [ ] **Running instructions:** a README or linked guide with the dependencies, configuration and steps needed to obtain data, set up the database, run the product and tests, and reproduce key results. List known issues.

## Prompt engineering

- [ ] **Representative prompt examples:** a small sample per associate from AI-assisted development or analysis, including relevant follow-up prompts. Show the purpose, prompt, response, checks, and what was changed, rejected or accepted and why. Identify the associate and link to related work where possible.

Assessment looks for problem framing, relevant context and constraints, critical review and iteration. Prompt length, style or volume are not scored. Follow the [AI-assisted working guidance](ways-of-working.md#ai-assisted-development-and-prompt-engineering).

## Delivery and collaboration

- [ ] **Delivery record:** a maintained Jira board with tickets recording owners, priorities, acceptance criteria and outcomes; ticket history or comments showing progress, dependencies and how blockers were handled.
- [ ] **Working agreements:** a shared page or repository document recording the Definition of Done and agreed coordination, branching, review and knowledge-sharing arrangements.
- [ ] **Contribution and review history:** merged pull requests linked to tickets, with review comments and responses visible. Identify shared contributions through co-authored commits, PR descriptions or ticket notes.
- [ ] **Retrospective outcomes:** retrospective notes recording successes, difficulties and three to five actionable improvements. Use the [brief and template](retrospective.md) to guide the discussion.

## Final showcase and individual preparation

- [ ] **Presentation and demonstration:** final slides or presentation notes covering findings, supporting evidence, limitations, key decisions, teamwork, lessons and next steps, plus a live demonstration of the agreed MVP. Follow the [Showcase Brief](showcase.md), with every associate taking an active part.
- [ ] **Individual contributions:** identifiable PRs, tickets, analysis or review contributions for each learner, including their role in shared work. Each learner should be ready to explain these and the overall solution.

Tutors record observations separately; learners do not need to duplicate them.
