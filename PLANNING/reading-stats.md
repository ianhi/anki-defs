# Reading statistics over time

Status: **idea, not started** (Ian, 2026-10-26). Fun for users, not urgent.

## Wanted

Track reading activity so the app can report statistics over time, e.g. per day/week:

- **Words looked up** (taps in the Reader that opened a definition; cached repeats count once?).
- **Words read**: only counted when the user is actually reading, not when they just scroll
  through a whole page. Two options Ian mentioned:
  - detect active reading (time on a passage with plausible scroll pace, taps, visibility), or
  - count a passage when the user marks it as read ("Mark as read" button).
    The explicit button is simpler and honest; active detection could add time-on-text.
- **Time spent reading** (active time only: tab visible, recent interaction).
- Possibly cards added from the Reader, stories read, new words met.

## Notes

- Free: no AI calls. Store events/aggregates server-side (session.db, next to the story
  library) so phone and desktop share them, like the books plan
  ([reader-sources-and-books.md](reader-sources-and-books.md)).
- A small stats view (Reader home or Usage page): totals and a simple chart over time.
- Words read = tokens of the passage (`tokenizePassage`), or unique words; decide which.
