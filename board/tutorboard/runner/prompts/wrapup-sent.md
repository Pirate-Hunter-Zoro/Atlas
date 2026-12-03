This session was taught bound to no course or project and was sent to %(subject)s only at its End, so nothing was written up while it ran. Before TUTOR.md, write it up there:

A write-up is a COURSE's, never a project's: a session sent to a subject under %(subject)s that is a project gets no write-up, and you say so before TUTOR.md.

1. From the recap above, take every agreed answer to an exercise -- never a rung toward one -- under the exercise's own label, in order. For each, run `board writeup add <label> --turn tNNNN --no-build` with the statement as posed, a `---` line, and their argument as they gave it on stdin, `tNNNN` being the turn that sent their page (`--no-page` for an answer they typed). The rules of board/TEACHING.md's "An agreed answer gets written up" hold: nothing goes in that they did not write, and an answer the recap does not show agreed stays out. Each solution opens with `\boardplan` (the goal and route, the moves written on the board), then a short numbered sequence of steps, one idea per step, math displayed, never a wall of prose or a transcription note; every problem has a short title and is reachable from the set's contents list.
2. Then run `board writeup build` once, and fix whatever it reports until it builds.
3. The session's uploads are already filed into %(subject)s/materials/. Leave them there.

Then bring TUTOR.md up to date as above. The session's End commits the write-up and TUTOR.md once you are done.
