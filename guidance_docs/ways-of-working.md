# Ways of Working / Delivery Expectations

Your team owns planning, delivery and product quality. These expectations support the [customer brief](customer-brief.md) and [technical constraints](technical-constraints.md). Agree working arrangements together and adapt them as needed.

## Planning and Jira

Maintain a shared Jira board with manageable tickets, each with a clear outcome, owner and appropriate acceptance criteria. Keep priorities, dependencies, blockers and status visible, including work awaiting review. Link relevant evidence, decisions and pull requests.

Bring progress evidence and clear questions to sponsor reviews. Update priorities after feedback or new findings, protect the agreed MVP and explain changes to the plan.

## Daily stand-ups

Hold a 10–15 minute stand-up every working day with the board visible. Each person should share progress, next steps and blockers or help needed.

Use it to coordinate work; take detailed problem-solving into smaller discussions afterwards. Tutors may observe, but the team runs the meeting and follows up on actions.

## Professional participation

Attend agreed sessions and meetings on time, prepared and engaged. Communicate lateness or absence early and follow up on missed decisions or actions.

Contribute useful updates, questions and discussion. Listen without interrupting, make space for others and share decisions without taking over their work. Participation is judged by usefulness, not frequency or volume.

Help colleagues understand and progress their work, seek help when needed and act on guidance or feedback. Be ready to evidence help given and received, and its impact, through PR discussions, pairing notes or ticket updates.

These behaviours inform individual assessment, taking account of agreed attendance arrangements and relevant circumstances.

## Branching, pull requests and code review

Use a shared Git repository accessible to the whole team. Agree branch naming and merge conventions early. Develop on branches and merge through pull requests.

- Keep changes focused and reference the Jira ticket in branch names, commit messages and pull requests.
- Explain what changed, why, how it was checked and any limitations or feedback needed.
- Have another team member review against the Definition of Done before merging. Give specific, constructive feedback and resolve comments together. Authors must understand their changes.
- Integrate regularly and allow time for review and integration in your plan.

Keep secrets and large source datasets out of version control.

## AI-assisted development and prompt engineering

Each associate should retain a small, representative sample of prompts and responses as they work, linked to relevant tickets, PRs or analysis. Record the purpose, checks, decisions and follow-up prompts using the [prompt engineering evidence criteria](evidence-checklist.md#prompt-engineering).

Assessment considers problem framing, context and constraints, critical review and iteration. Prompt length, style or volume are not scored. You remain responsible for understanding and checking AI-assisted work you use.

## Definition of Done

Record a shared Definition of Done at the start. Use these minimum checks where relevant:

- Acceptance criteria are satisfied and the outcome can be demonstrated.
- Another team member has reviewed the work and required feedback is addressed.
- Code or SQL runs, appropriate tests pass and the change works with the wider solution.
- Identifiers are meaningful and functions have accurate docstrings, meeting the [software quality expectations](technical-constraints.md).
- Relevant quality and security expectations are met.
- Documentation and evidence are updated so others can understand and use the result.
- Changes are merged into the shared repository.
- The Jira ticket records the outcome and links to supporting evidence.

Investigations need an evidence-supported finding or recommendation and identified follow-up work. Work awaiting review or integration remains unfinished.

## Team organisation and collective ownership

Agree who facilitates the team process and manages repository access. Delivery remains everyone's responsibility: help review and test shared work, adjust work allocation as priorities change and consider finishing existing work before starting more.

Everyone should understand the architecture and journey from source data to results. Use pairing, walkthroughs, rotating responsibilities or reviews so at least two people understand each critical component.

Record important decisions and their reasoning. Check understanding throughout so everyone can explain the product and their contribution at the showcase. Discuss problems without blame and apply lessons in daily work and the retrospective.

## Blockers and support

Raise blockers promptly on the relevant ticket. Explain what is blocked, what you have tried, the impact and the help or decision needed. Assign someone to follow up through resolution, escalating promptly if progress or milestones remain at risk.

Resolve what you can within the team. Seek tutor support for technical difficulties and sponsor clarification for business priorities and scope.
