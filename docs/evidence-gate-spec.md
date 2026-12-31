# Evidence gate rules (Mayank, with Hariom and Nidhi)
| Rule | Result | Test request |
|---|---|---|
| No quote | missing | Candidate has no supporting quote; the decision is not stated |
| Quote not found word for word | unclear | Quote is not an exact substring of the request |
| Quote crosses sentence boundaries | unclear | A quote must fit within a complete sentence |
| Containing sentence has negation, a hedge, or a vague term | unclear | `We don't need a login page.` with quote `need a login page` |
| Candidate adds a meaningful word, number, or date absent from the quote | unclear | Candidate `website with payments`, quote `website` |
| Another sentence appears to negate or revise the same detail | unclear | `Launch in May. Actually, make it June.` |
| Exact quote is specific, has no detected warning, adds no details, and has no detected conflict | confirmed | `Build a website.` with candidate `website` and quote `website` |

Unclear is the default for any quoted candidate that fails a check. A missing quote is Missing because no decision was stated. Conflict detection is intentionally conservative and rule-based; it can miss sarcasm, subtle contradictions, or changes expressed with unrelated wording. A Confirmed status means the text is supported by the request under these checks, not that it is guaranteed true. Measure false confirmations and the rate of correct points left Unclear; strict checks can reduce recall, especially for paraphrases and Hinglish.
