# The visual intro

## Why

A new player knows nothing about the game. A tour that explains it is dull. The intro shows the promise first
(their name in tomorrow's paper), then hands them the first story to play, and ends at the first real job.
The owner wants to see who watches it, where they stop, who skips it, what they choose and what they do next.

A throwaway prototype was shown and accepted as a start on 2026-12-26.

## Approaches

1. **In the web app, over the opening that exists** (chosen). The page draws it; the choice goes to the game
   as the tap or text it already is, so rules, payment and the model's story stay where they are.
2. A video in the chat. Plays at once, but nothing to touch and no name on it.
3. Pictures in the chat. Simplest, and it looks like any tour.

## What the player sees

Eight frames: tomorrow's headline with their face, back to today, the ticking bag on the bus, the choice,
what happened (the game's own answer), the police file, three lights in the city, the empty headline with the
button of the first job. «رد کن» in frames 1 to 3 jumps to the choice, not out of the story.

## Rules

- It is shown on the page to those whose opening waits for an answer and who have no job or action yet. The
  server decides (`intro` and `opening` in `/api/state`); the page remembers nothing.
- In the chat the opening message gets one more button that opens the page, above the three that exist. Without
  `WEB_URL` nothing changes.
- A choice on the page is `open:run`, `open:mine` or a written text. It is paid once, by `opening.finish`.
- The page sends no new kind of request to play.

## Counting

The behavior report's journal is the one record. The page says `intro:1` to `intro:8`, `intro:skip:N` and
`intro:way:run|mine|write` and `intro:done` to `/api/seen`; the game notes `intro:offered` when it sends the button. Choices and the first job
are in the journal already, as taps. The PDF gets a funnel that counts each player once in each step, so a
replay or a double tap adds nothing, and shows those who skipped apart from those who watched.
`/forget` cleans the journal, so nothing new has to be deleted.

## When something breaks

| What | State | What the player sees | What to do |
|---|---|---|---|
| The page does not open | the opening waits | the three buttons in the chat | tap one |
| The page is closed in the middle | the opening waits | the intro again | watch or skip |
| The choice does not arrive | nothing changed | the choice again, with a note | tap again |
| The text is against the rules | the opening waits | the game's answer, the choice again | write another |
| The text is another goal | the opening waits | the intro closes, the talk shows the job | play it |
| A count cannot be sent | the game goes on | nothing | nothing |

## Left to the builder

The pictures, the timing and the layout.
