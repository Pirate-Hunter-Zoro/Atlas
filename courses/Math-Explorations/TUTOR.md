# Math Explorations

## Where things are

- The book is A Course in Galois Theory; chapters.tsv lists its chapters. Each is chapters/chNN-slug/ with notes/, homework/ and handwritten/; reading/ (the excerpt) and textbook/ stay out of git.
- latex/coursemacros.sty is the shared preamble.
- Worksheets live in homework/<sheet>/ with the typeset .tex and handwritten/ beside it.
- Write-ups live in the actual homework document: a chapter's homework/ set or a worksheet under homework/. Bind the sitting with `board writeup use <set>` before the first add. A docs/<session>/writeup.tex is never the destination.

## Now

Chapter 08's sheet is Galois Theory at Work (Problems 24-31), all posed in `ch08-homework.tex` with titles; 08.1 stays written up. Problem 24 is pinned. Parts (a), (b) and the first conclusion of (c) ($\FF_p(\bar\zeta)=\FF_{p^f}$) are proved and written up in `ch08-homework.tex` (PDFs rebuilt). Card 0178 repeats the open rung: for a monic irreducible factor $g$ of $\bar\Phi_n$ and a root $\alpha$ of $g$, use $\overline{x^n-1}=\prod_{d\mid n}\bar\Phi_d$ and separability ($p\nmid n$) to rule out order $d<n$, hence order is $n$. Next: order $n$ for $\alpha$ and every root, then $\deg g=[\FF_p(\alpha):\FF_p]=f$, then degrees add to $\varphi(n)$ giving $\varphi(n)/f$ factors, then write up 24(c). Problems 25-31 wait in order.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` finds no solution region there and `board writeup add` duplicates. Write-ups there are edited directly in the `\begin{solution}` block and rebuilt with `board writeup build`; done that way for (d). A marker-aware `writeup add` waits for a worktree. In `ch08-homework.tex` the marker regions are present and `writeup add` works.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups there are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree. Write up (e) only once its whole statement is proved (after (iv)/(v)), never a rung.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups here are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree.

## Done recently

- 0178 (file 0178): wrote the proved first conclusion of 24(c) into `ch08-homework.tex` and repeated the order-of-$\alpha$ question.
- 0177: credited $\alpha^n=1$; asked to rule out order $d<n$ using the cyclotomic factorization and separability ($p\nmid n$).
- 0176: credited the squeeze $d=f$, hence $\FF_p(\bar\zeta)=\FF_{p^f}$; asked to show $\alpha$ has exact order $n$ and $\deg g=f$.
- 0174-0175: gave $f\le d$ from $n\mid p^d-1$, $d\mid f$ from the tower law, then $d=f$.
- 0173: pinned that roots of $x^{p^f}-x$ are exactly $\FF_{p^f}$; asked $n\mid p^d-1$.
- 0169-0172: posed 24(c); established $\bar\zeta\in\FF_{p^f}$ and $n\mid p^m-1$.
- 0166-0168: posed and wrote up 24(a), posed and closed 24(b).
- 0163-0165: closed 08.1, posed the assigned sheet 24-31.
- 0150 and earlier: ch07 13-23 complete and typed; 08.1 completed.
