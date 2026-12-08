# Math Explorations

## Where things are

- The book is A Course in Galois Theory; chapters.tsv lists its chapters. Each is chapters/chNN-slug/ with notes/, homework/ and handwritten/; reading/ (the excerpt) and textbook/ stay out of git.
- latex/coursemacros.sty is the shared preamble.
- Worksheets live in homework/<sheet>/ with the typeset .tex and handwritten/ beside it.
- Write-ups live in the actual homework document: a chapter's homework/ set or a worksheet under homework/. Bind the sitting with `board writeup use <set>` before the first add. A docs/<session>/writeup.tex is never the destination.

## Now

Card 0150 closes (e). On t0032-r4 they corrected both sides to $\varphi(n)$ and wrote the injection-into-bijection sentence, so problem 23 is complete in all five parts. (e) is now fully typed into ch07-homework.tex — the `\textbf{(e)}` enumerate, edited directly (marker-less), steps (i)-(v) — and the formal PDF rebuilt with `board writeup build`.

Next: they flagged a question about (d) to ask once (e) was written up. Card 0150 invites it; answer that before anything else.

Problem 23 was the last on the sheet (13-23 all present in the file). After their (d) question, the set is done.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups here are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree. Write up (e) only once its whole statement is proved (after (iv)/(v)), never a rung.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups here are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree.

## Done recently

- 0150: (e) closed on t0032-r4 (φ(n) both sides, bijection→isomorphism); typed (iii)-(v) into the `\textbf{(e)}` enumerate and rebuilt. Problem 23 complete.
- 0149: credit t0032-r3 degree ($[\QQ(\zeta_n):\QQ]=\varphi(n)$); corrected their "both sides have $n$ elements" to $\varphi(n)$; posed the bijection sentence to close (e).
- 0148: (iv) agreed on t0032-r2 ($f=\Phi_n$; irreducible since minimal polynomial). Stated (e) not closed; posed the degree rung.
- 0147: (e)(iii) induction step agreed on t0032-r1; posed (iv).
- 0146 posed the (iii) step: induction on $k$, base $k=1$, step via prime $p\mid k$ and (d) at $\zeta^{k/p}$.
- 23(e)(i),(ii) transcribed into ch07-homework.tex as a new `\textbf{(e)}` enumerate (edited directly, marker-less); formal PDF rebuilt.
- 23(d) closed on t0025-r33 (card 0140), typed into problem 23; both ch07 PDFs rebuilt.
- 23(c) typed (cards 0127-0132): $\Phi_8=x^4+1$, $\Phi_9=x^6+x^3+1$, $\Phi_{12}=x^4-x^2+1$, $\Phi_{15}=x^8-x^7+x^5-x^4+x^3-x+1$, $\Phi_{18}=x^6-x^3+1$.
- 23(a),(b) typed earlier (0102,0104,0124-0126).
- 13-22 all closed and typed (22(g) on t0019-r29, card 0089).
