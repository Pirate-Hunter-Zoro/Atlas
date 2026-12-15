# Math Explorations

## Where things are

- The book is A Course in Galois Theory; chapters.tsv lists its chapters. Each is chapters/chNN-slug/ with notes/, homework/ and handwritten/; reading/ (the excerpt) and textbook/ stay out of git.
- latex/coursemacros.sty is the shared preamble.
- Worksheets live in homework/<sheet>/ with the typeset .tex and handwritten/ beside it.
- Write-ups live in the actual homework document: a chapter's homework/ set or a worksheet under homework/. Bind the sitting with `board writeup use <set>` before the first add. A docs/<session>/writeup.tex is never the destination.

## Now

Chapter 07's sheet (Problems 13-23) is complete. The student uploaded Galois Theory at Work (Problems 20-31) and directed us to Problems 24-31. All eight statements (24-31) are posed in `ch08-homework.tex` with titles; 08.1 stays written up. Problem 24 (how primes split in Q(zeta_n)) is pinned and part (a) is posed: prove Phi-bar_n is separable from Problem 23(a) and the derivative test. Problems 25-31 wait in order.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups there are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree. Write up (e) only once its whole statement is proved (after (iv)/(v)), never a rung.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups there are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree. Write up (e) only once its whole statement is proved (after (iv)/(v)), never a rung.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups here are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree.

## Done recently

- 0163: credited t0032-r10 (injectivity of h' from B not in h(A) and h one-one; extension by w in W\A contradicts maximality), closed 08.1 and the set; wrote both parts into `ch08-homework.tex`, filed r10, built PDFs.
- 0162: posed the extension rung with w in W\A and h'(w)=B; told student no formula for B is needed.
- 0161: credited injectivity of h from t0032-r8; closed chain upper bound; posed getting B outside h(A) via part (i).
- 0159: re-posed the comparability argument for well-definedness of h after the student called it "by definition".
- 0154: conceded 08.1(i) was right; wrote (i) into ch08-homework.tex via `board writeup add 08.1`; posed 08.1(ii) (Zorn's lemma).
- 0151: confirmed ch07 set 13-23 complete; parked the (d) question at their request; asked whether to open ch08.
- 0150: (e) closed on t0032-r4 (phi(n) both sides, bijection->isomorphism); typed (iii)-(v) into the `\textbf{(e)}` enumerate and rebuilt. Problem 23 complete.
- 0154 and earlier: ch07 13-23 complete and typed; ch08 08.1(i) written up.
- 0166: posed Problems 24-31 from Galois Theory at Work into `ch08-homework.tex`; asked Problem 24(a).
