# Math Explorations

## Where things are

- The book is A Course in Galois Theory; chapters.tsv lists its chapters. Each is chapters/chNN-slug/ with notes/, homework/ and handwritten/; reading/ (the excerpt) and textbook/ stay out of git.
- latex/coursemacros.sty is the shared preamble.
- Worksheets live in homework/<sheet>/ with the typeset .tex and handwritten/ beside it.
- Write-ups live in the actual homework document: a chapter's homework/ set or a worksheet under homework/. Bind the sitting with `board writeup use <set>` before the first add. A docs/<session>/writeup.tex is never the destination.

## Now

Card 0152 opened ch08 (The algebraic closure of a field) and posed problem 08.1 (Garling, Exercise 8.1) in full. The write-up is bound to the accessible `chapters/ch08-algebraic-closure-of-a-field/homework/ch08-homework.tex` (pass the full path to `board writeup use`; the bare name `ch08` resolves to the formal copy). The student is on 08.1(i): for $V\subset U$ and $f\colon V\to\mathcal{P}(U)$, show $f$ is not onto via $D=\{x\in V : x\notin f(x)\}$. Next: their proof of (i), then 08.1(ii) by Zorn's lemma. The ch07 set 13-23 is complete; the (d) question remains parked.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups here are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree. Write up (e) only once its whole statement is proved (after (iv)/(v)), never a rung.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups here are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree.

## Done recently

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
