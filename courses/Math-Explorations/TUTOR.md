# Math Explorations

## Where things are

- The book is A Course in Galois Theory; chapters.tsv lists its chapters. Each is chapters/chNN-slug/ with notes/, homework/ and handwritten/; reading/ (the excerpt) and textbook/ stay out of git.
- latex/coursemacros.sty is the shared preamble.
- Worksheets live in homework/<sheet>/ with the typeset .tex and handwritten/ beside it.
- Write-ups live in the actual homework document: a chapter's homework/ set or a worksheet under homework/. Bind the sitting with `board writeup use <set>` before the first add. A docs/<session>/writeup.tex is never the destination.

## Now

Chapter 08's sheet is Galois Theory at Work (Problems 24-31), all posed in `ch08-homework.tex` with titles; 08.1 stays written up. Problem 24 is pinned. Parts (a) and (b) are proved and written up (t0032-r13 filed as 24(b)). Card 0169 posed 24(c) and asked the first rung: if $\bar\zeta\in\FF_{p^m}$ then $n\mid p^m-1$. Next: credit that, reach the least such $m$ (the order of $p$ modulo $n$), then the count $\varphi(n)/f$ of factors of degree $f$. Problems 25-31 wait in order.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` finds no solution region there and `board writeup add` duplicates. Write-ups there are edited directly in the `\begin{solution}` block and rebuilt with `board writeup build`; done that way for (d). A marker-aware `writeup add` waits for a worktree. In `ch08-homework.tex` the marker regions are present and `writeup add` works.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups there are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree. Write up (e) only once its whole statement is proved (after (iv)/(v)), never a rung.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups here are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree.

## Done recently

- 0169: credited 24(b) closing lines; wrote 24(b) into `ch08-homework.tex` (rebuilt PDF); posed 24(c), asking why $\bar\zeta\in\FF_{p^m}$ forces $n\mid p^m-1$.
- 0168: answered 24(b) questions: defined $\bar\zeta$ and the bar; explained why $\bar\Phi_e$ and $\bar\Phi_n$ vanishing at $\bar\zeta$ forces a repeated root of $x^n-1$, contradicting squarefreeness; asked for the closing sentence of (b).
- 0167: credited 24(a) from t0032-r11 (derivative $nx^{n-1}$ shares no root with $x^n-1$, so squarefree, hence its divisor $\bar\Phi_n$ is squarefree); wrote 24(a) into `ch08-homework.tex`; posed 24(b), asking to rule out $d<n$.
- 0166: posed Problems 24-31 from Galois Theory at Work into `ch08-homework.tex`; asked Problem 24(a).
- 0163: closed 08.1 and the set; wrote both parts into `ch08-homework.tex`, filed r10, built PDFs.
- 0162: posed extension rung with $w\in W\setminus A$ and $h'(w)=B$.
- 0161: credited injectivity of $h$; posed getting $B$ outside $h(A)$ via part (i).
- 0150 and earlier: ch07 13-23 complete and typed; 08.1 completed.
