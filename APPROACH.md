# The Approach

*The truth, derived — never maintained.*

Keisaku is software built to prove one claim: the state of a body of work should be read from the work, not kept beside it. Anything kept in sync by hand will drift.

## What failed

I run about thirty projects. For a long time I tried to hold the state of all of them in my head, and when that stopped working I did what everyone does. I built a board.

The board did not stick. Not because it was badly built. It was a second copy of the truth that I had to feed, and the moment I stopped feeding it, it lied.

The survey documents failed the same way, only slower. A status file is true the day it is written and stale the day after. Three of them sat in a repository root, each one confident, each one wrong about something different.

Meanwhile the real state was never missing. Git knew where every repository stood. Each project's documents knew what it was. The notes I wrote at the end of a working session knew what had just happened and what came next. Every source was individually true and collectively invisible. There was no surface that read them all at once — so I carried the aggregate in my head, and every cold start paid to rebuild it. A cold start cost me minutes, and cost an agent tens of thousands of tokens before any work began.

The failure was not the board. It was the second copy.

## The rules

**One home per fact.** A project's name lives in its README. Its license lives in its LICENSE file. Its dates live in its git history. Where it stands lives in the state-summary block its own process already keeps. Keisaku reads each fact from its home and holds none of them. When two places disagree, one of them is not the home, and the tool says which.

**Derived fields are overwritten.** Each project carries a `.keisaku.json` at its root. It is a build artifact, treated like a lockfile. Edit a derived field by hand and the next refresh takes the edit away. That is the mechanism. A file that tolerates hand edits is a file someone has to remember to edit.

**Judgment is entered once, where it lives.** Some things no artifact can tell you: how much a project matters, whether it is public, what it belongs with. Those are judgments, and they are yours. Keisaku keeps a project's judgments in that project's own file, and the ones that span projects — what belongs with what — in the manifest. They are classified so that no ingest will ever touch them. A judgment is absent until you make it. Nothing is guessed on your behalf.

**Every field declares who may write it and who may read it.** Derived, judged, or a derived default a judgment can beat. Public or private. The classification sits on the field's own declaration, and the merge and the public feed are both read off those declarations. There is no second table to fall out of step.

**Hot state is never kept in the record.** Where a project stands today — its last step, its next step, what is holding it up — is read fresh from the project's state-summary block at every look. The project's own file holds none of it, because a stored copy of hot state is stale by definition. The composed views carry it, and they are rebuilt on every run.

**The stick flags. It never invents.** A licence file that does not state its version yields no licence, not a guessed one. A state-summary block that does not parse yields a flag naming what is missing, and the record still emits. A damaged file is preserved and reported, never rewritten. The tool degrades one project at a time and tells you what it could not read.

**Private until you say otherwise.** Nothing reaches the public feed unless a person marked that project public, and what reaches it is only the fields declared public. The state-summary — your next steps, your holdups — is private by construction. Of all of it, only the stage crosses, reduced to one of three words.

**The record is the files.** It keeps no database and no account, and it runs no server beyond your own machine. The per-project files are the record, and the aggregate is a view composed from them on request. Delete the aggregate and nothing is lost.

## Why it needs the Ho System

Keisaku is the companion to a method.

The [Ho System](https://github.com/sageframe-no-kaji/ho-system) asks a practitioner to end every working session by stating where the build stands: what was completed, the single next step, what is blocked, where the project sits in its life. Four lines, at a fixed path, in a fixed form. The method asks for this because the next session — yours or an agent's — needs it to begin.

That block is the whole reason keisaku can exist. The practitioner is already writing the truth down, once, in the place it belongs, as part of work they were doing anyway. Keisaku reads thirty of those blocks and shows them on one page. It asks for nothing the method did not already ask for.

Without the method there is no block, and without the block there is nothing to derive. A repository with a README and a git history will show its name and its dates. It will not show where it stands, because nobody wrote that down.

## What it costs

One file is kept by hand. The manifest lists which folders are projects, because which of your repositories count as works is a judgment no artifact carries. Everything else in it is optional.

## The name

The keisaku (警策) is the stick carried in a Zen meditation hall. It does no work of its own. It tells you where you are, and it prods where attention has drifted.

The tool makes no truth. It reflects the state of the work, and it flags the holdup.
