This session was taught bound to no subject and was sent to %(subject)s only at its End. Before TUTOR.md, handle any write-up by the subject's kind:

A write-up is a COURSE's, never a project's and never a media subject's. If %(subject)s is a course, write it up there:

1. From the recap above, take every agreed answer to an exercise -- never a rung toward one -- under the exercise's own label, in order. For each, run `board writeup add <label> --turn tNNNN --no-build` with the statement as posed, a `---` line, and their argument as they gave it on stdin, `tNNNN` being the turn that sent their page (`--no-page` for an answer they typed). The rules of board/TEACHING.md's "An agreed answer gets written up" hold: nothing goes in that they did not write, and an answer the recap does not show agreed stays out. A hand-in has no strategy section and no `\boardplan`: each solution starts with a short numbered sequence of steps, one idea per step, math displayed, never a wall of prose or a transcription note; every problem has a short title and is reachable from the set's contents list. On minimal path sets or minimal cut sets, draw the circuit for each component (both A and B) as a LaTeX diagram and cite DeepSeek as the tool that wrote that LaTeX; on any plotted graph (phi(p), r(p(t))), type up the Mathematica code that yields it beside the figure. Never revisit a corrected erratum: state the correct result plainly.
2. Then run `board writeup build` once, and fix whatever it reports until it builds.
3. The session's uploads are already filed into %(subject)s/materials/. Leave them there.

If %(subject)s is a project or a media subject, it gets no write-up: do not run `board writeup add` or `board writeup build`, make no LaTeX and no PDF, and say so before TUTOR.md. For a media subject, follow board/COMPANION.md, keep its guide and progress as they are, and leave its uploads in %(subject)s/materials/.

Then bring TUTOR.md up to date as above. The session's End commits the write-up, %(subject)s's guide and progress when media, and TUTOR.md once you are done.
