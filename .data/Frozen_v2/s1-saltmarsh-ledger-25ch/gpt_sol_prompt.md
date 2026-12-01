# GPT Sol prompt: The Saltmarsh Ledger (s1-saltmarsh-ledger-25ch)

Paste message 1 once, then each batch message in order. Save the replies, unedited, into one
Markdown file. Record the exact model name shown in the UI, the date and any settings in story_manifest.json.

## Message 1: setup

```text
You are writing an original novel, "The Saltmarsh Ledger", in English.
Genre: mystery / small-town crime. Point of view: first person (Nell Carrow), past tense.
Length: 25 chapters, 1200-1800 words each. I will ask for a few chapters at a time.

PREMISE (for you only; reveal things only in the chapter where the story bible says so):
Nell Carrow, an insurance claims investigator, is sent to the fishing town of Gullhaven to assess a life-insurance claim on harbor master Edwin Pryce, who drowned in the tide lock. Edwin raised his policy three months before he died. Several townspeople lie to her, some to protect themselves and some to protect others. The killer is the harbor clerk Owen Hale, who drowned Edwin in the warehouse cistern and moved the body to the lock.

STYLE RULES:
- Fair-play mystery: every clue the reader needs is on the page before the reveal.
- Witnesses lie. When a character makes a claim, write it as their claim; do not let the narration confirm it.
- Nell is dry, observant and tired; she notices hands, clothes and paperwork.
- Weather and tide matter. Keep the tide-lock mechanics consistent with the world rules.

CHARACTERS:
- Nell Carrow: narrator, insurance claims investigator, 38
- Edwin Pryce: victim, Gullhaven harbor master, 61
- Marian Pryce: Edwin's widow, the claimant
- Tobias Reed: boatyard owner, Marian's brother, owed Edwin money
- Owen Hale: young harbor clerk with a stammer; the killer
- Constable Ravi Desai: local constable; Owen's cousin
- Agnes Moll: lighthouse keeper
- Lettie Shaw: barmaid at the Anchor
- Mrs. Quill: Marian's elderly neighbour

PLACES:
- Gullhaven tide lock: stone lock chamber between harbor and river
- The Anchor: pub on the quay; Nell lodges there
- Wick Lane salt warehouse: boarded-up; has a rainwater cistern
- Gull Point lighthouse: Agnes keeps the lamp-room log
- Harbor office: Edwin and Owen's workplace
- Reed's boatyard: Tobias's yard across the creek

OUTLINE:
- Ch 1: Nell drives into Gullhaven; reads the claim file; first look at the tide lock and its keeper.
- Ch 2: Edwin's body was found at dawn; Nell sees the body at the mortuary and the coroner's preliminary view.
- Ch 3: Cold first meeting with Constable Ravi Desai; Nell interviews Tobias at the boatyard.
- Ch 4: Interview with the widow Marian in her kitchen.
- Ch 5: Nell reads harbor accounts in the office; finds the payments and the company behind them.
- Ch 6: Visit to Agnes at the lighthouse; the lamp-room log.
- Ch 7: Nell meets Owen at the harbor office; he speaks warmly of Edwin; Ravi drops by and the two are family.
- Ch 8: Sunday at the seamen's chapel; Nell learns the harbor fund custom.
- Ch 9: Nell asks the lock-keeper for the lock book and finds a page cut out.
- Ch 10: Quiet night chapter: Nell alone at the Anchor remembers her father.
- Ch 11: Busy night at the Anchor; Lettie remembers Tobias's evening.
- Ch 12: Nell confronts Tobias; he changes his story.
- Ch 13: Ravi brings Nell the full coroner's report; they agree to cooperate.
- Ch 14: Nell and Ravi break into the Wick Lane warehouse.
- Ch 15: A storm cuts the town off; character chapter with Lettie and Nell; no new case facts.
- Ch 16: Mrs. Quill's testimony; Marian admits what she did that night.
- Ch 17: Nell rereads the lighthouse log in daylight and confronts Agnes.
- Ch 18: In the harbor office safe Nell finds Edwin's unsent letter.
- Ch 19: Nell discovers that Ravi has had the missing lock page all along; bitter argument.
- Ch 20: Regatta day; Agnes, shaken, tells Nell who asked her to change the log.
- Ch 21: Ravi comes to Nell at night and makes a promise.
- Ch 22: The boatyard night watchman's evidence; Tobias hands Nell a key.
- Ch 23: Owen confesses in the harbor office; evidence recovered; Ravi keeps his word.
- Ch 24: Nell writes her claim recommendation and explains it to Marian.
- Ch 25: Epilogue: the harbor fund and the company are settled; Nell drives out.

HARD RULES:
- Every chapter starts with exactly one H1 heading: # Chapter {n}: <title>. No other H1 headings.
- Each batch lists facts that must appear in a given chapter. Show each fact clearly enough that an
  attentive reader could state it afterwards, but in your own words, never copied from the list.
- Never reveal or hint at a fact before its chapter, except where the outline asks for a clue.
- Facts marked CLAIM are things a character says or believes that are untrue. Write them as that
  character's words or belief; the narration must not confirm them.
- Do not invent major plot facts that contradict the bible. Small invented details are fine.
- Output only the chapters: no notes, summaries or questions.
Reply 'Ready' and wait for the first batch.
```

## Message 2: chapters 1-5

```text
Write chapters 1 to 5.
Facts that must appear:
- Ch 1: Nell comes to Gullhaven to assess Marian's life-insurance claim on Edwin Pryce; Edwin had raised the policy amount three months before his death.
- Ch 1: The Gullhaven tide lock may only be opened at slack high water, and the lock-keeper records every opening, with time and operator initials, in the lock book.
- Ch 2: Edwin's body is found in the lock chamber at dawn; the coroner's preliminary view is drowning between 11 p.m. and 1 a.m.
- Ch 2: Edwin's watch chain has an empty ring: the small brass key he always carried on it is missing.
- Ch 3: CLAIM (untrue): Tobias Reed claims he was drinking at the Anchor until midnight on the night Edwin died.
- Ch 3: Constable Ravi Desai is openly hostile to Nell; he calls insurance investigators vultures and refuses to share police files.
- Ch 4: Marian says Edwin was afraid of deep water and never went near the lock after dark.
- Ch 4: CLAIM (untrue): Marian claims she slept through the night and heard nothing.
- Ch 5: The boarded-up salt warehouse on Wick Lane is owned by Marram Holdings, a company that Edwin secretly controls.
- Ch 5: The harbor accounts show years of 'dredging fees' paid to Marram Holdings for dredging that never happened.
```

## Message 3: chapters 6-10

```text
Write chapters 6 to 10.
Facts that must appear:
- Ch 6: CLAIM (untrue): Agnes shows Nell a lamp-room log entry recording a small boat with no running lights near the lock at 11:40 p.m., heading toward the boatyard creek.
- Ch 7: Owen says Edwin was 'like a father' to him and that he owes Edwin his job.
- Ch 7: Owen Hale is Constable Ravi Desai's younger cousin; Ravi helped raise him.
- Ch 8: By Gullhaven custom, the widow of a harbor man receives a 'salt share' from the harbor fund, but only if the death is ruled an accident, not suicide or crime.
- Ch 9: The lock book page for the night of Edwin's death has been cut out with a blade.
- Ch 10: Nell's father, a ferryman, was ruled drowned by accident; she later proved he was pushed, and she never accepts a drowning verdict without checking it.
```

## Message 4: chapters 11-15

```text
Write chapters 11 to 15.
Facts that must appear:
- Ch 11: Lettie the barmaid says Tobias left the Anchor at about 10:15 p.m., not midnight.
- Ch 12: Tobias admits he left the pub early to meet Edwin at the boatyard about money he owed, and says Edwin never came.
- Ch 13: Ravi shares the full coroner's report with Nell; they agree to work the case together.
- Ch 13: The coroner finds fresh water, not seawater, in Edwin's lungs and bruises on his wrists: he was held under fresh water and the body was moved to the lock.
- Ch 14: Inside the Wick Lane warehouse Nell finds a rainwater cistern, dried scuff marks beside it, and an empty brass lockbox whose keyhole fits a small key.
```

## Message 5: chapters 16-20

```text
Write chapters 16 to 20.
Facts that must appear:
- Ch 16: Mrs. Quill saw Marian walking toward the harbor with a lamp at 12:30 a.m.; Marian admits she went out looking for Edwin and lied to protect herself.
- Ch 17: The 11:40 boat entry in the lighthouse log is in different ink; Agnes admits she added it days later because someone asked her to.
- Ch 18: In the harbor office safe Nell finds Edwin's unsent letter to the harbor board blaming Owen for the missing dredging money.
- Ch 19: Nell discovers Ravi has had the cut lock page all along; it shows the lock opened at 1:10 a.m. with the initials O.H. Ravi hid it to protect Owen, and Nell breaks with him.
- Ch 20: Agnes tells Nell it was Owen who asked her to add the boat entry pointing toward the boatyard.
- Ch 20: On regatta day the tide lock is opened ceremonially for the boat parade while the town band plays.
```

## Message 6: chapters 21-25

```text
Write chapters 21 to 25.
Facts that must appear:
- Ch 21: Ravi promises Nell he will hand the cut lock page to the county inspector by Friday.
- Ch 22: The boatyard night watchman saw Tobias waiting alone at the yard until 12:45 a.m., confirming his second account.
- Ch 22: Tobias gives Nell the key to the boatyard office so she can check his books.
- Ch 23: Owen confesses: he confronted Edwin at the warehouse about the letter, held him under in the cistern, carted the body to the lock and opened it at 1:10 a.m. to fake a fall.
- Ch 23: Edwin's small brass key is found in Owen's desk drawer.
- Ch 23: Ravi keeps his promise and hands over the lock page; he and Nell reconcile.
- Ch 24: Nell learns Edwin raised the policy so Marian would be provided for if his embezzlement came out, and recommends paying the claim.
- Ch 25: Marram Holdings is dissolved and the harbor fund restores Marian's salt share.
```
