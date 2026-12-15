# Math Explorations

## Where things are

- The book is A Course in Galois Theory; chapters.tsv lists its chapters. Each is chapters/chNN-slug/ with notes/, homework/ and handwritten/; reading/ (the excerpt) and textbook/ stay out of git.
- latex/coursemacros.sty is the shared preamble.
- Worksheets live in homework/<sheet>/ with the typeset .tex and handwritten/ beside it.
- Write-ups live in the actual homework document: a chapter's homework/ set or a worksheet under homework/. Bind the sitting with `board writeup use <set>` before the first add. A docs/<session>/writeup.tex is never the destination.

## Now

On 08.1(ii). Student's t0032-r9 (slate) answered the rung: h: A→P(U) cannot be onto by (i) since A is a proper subset of U, so some B ∈ P(U) lies outside h(A); they were stuck trying to write B as a formula, and card 0162 told them an explicit B is unnecessary. Card 0162 posed the next rung: with w ∈ W\A, define h' on A∪{w} by h'|_A = h, h'(w) = B, and show h' is one-one (B ∉ h(A) and h one-one). Next: check (A∪{w}, h') ∈ P (A∪{w} ⊆ W, contains V, extends f), so it properly extends (A,h), contradicting maximality; conclude A = W and g = h. When all of 08.1 is agreed, re-run `board writeup add 08.1` with both (i) and (ii). ch07 set 13-23 complete; the (d) question remains parked.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups there are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree. Write up (e) only once its whole statement is proved (after (iv)/(v)), never a rung.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups there are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree. Write up (e) only once its whole statement is proved (after (iv)/(v)), never a rung.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups here are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree.

## Done recently

- 0159: re-posed the comparability argument for well-definedness of $h$ after the student called it "by definition".
- 0151: confirmed ch07 set 13-23 complete; parked the (d) question at their request; asked whether to open ch08.
- 0150: (e) closed on t0032-r4 (phi(n) both sides, bijection->isomorphism); typed (iii)-(v) into the `\textbf{(e)}` enumerate and rebuilt. Problem 23 complete.
- 0149: credit t0032-r3 degree; corrected "both sides have n elements" to phi(n); posed the bijection sentence.
- 0148: (iv) agreed on t0032-r2 (f=Phi_n; irreducible since minimal polynomial); posed the degree rung.
- 0147: (e)(iii) induction step agreed on t0032-r1; posed (iv).
- 0146 posed the (iii) step: induction on k, base k=1, step via prime p|k and (d) at zeta^{k/p}.
- 23(e)(i),(ii) transcribed into ch07-homework.tex (edited directly, marker-less); formal PDF rebuilt.
- 23(d) closed on t0025-r33 (card 0140), typed; both ch07 PDFs rebuilt.
- 23(c) typed (cards 0127-0132): Phi_8, Phi_9, Phi_12, Phi_15, Phi_18.
- 23(a),(b) typed earlier (0102,0104,0124-0126).
- 13-22 all closed and typed (22(g) on t0019-r29, card 0089).
- 0154: conceded 08.1(i) was right; wrote (i) into ch08-homework.tex via `board writeup add 08.1`; posed 08.1(ii) (Zorn's lemma).
- 0161: credited injectivity of h from t0032-r8; closed chain upper bound; posed getting B outside h(A) via part (i).
