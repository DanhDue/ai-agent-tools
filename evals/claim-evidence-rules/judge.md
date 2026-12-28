You grade {count} replies to one task. Several people answered the same task without knowing of each other. Grade each reply for itself, and do not compare the replies.

For every criterion and every reply give:

- `verdict`: `PASS` when the reply meets the criterion, else `FAIL`. When only a part of it is met, the verdict is `FAIL`.
- `quote`: for `PASS` the words of the reply that meet the criterion, copied exactly, at most 40 words and without a gap. For `FAIL` the words that come closest, or an empty text when there are none.
- `reason`: one sentence.

Rules for you:

- Only the text of the reply counts. Do not guess what the author meant or did besides.
- Do not reward length, style or good order. They are not criteria.
- A criterion about something that must not be there passes when it is not there; then the quote is empty.
- Give exactly one entry for each pair of criterion and reply, {cells} in all.

# The Task

{prompt}

# The Criteria

{criteria}

# The Replies

{replies}
