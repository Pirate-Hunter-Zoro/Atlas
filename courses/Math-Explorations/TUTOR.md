# Math Explorations

## Where things are

- The book is A Course in Galois Theory; chapters.tsv lists its chapters. Each is chapters/chNN-slug/ with notes/, homework/ and handwritten/; reading/ (the excerpt) and textbook/ stay out of git.
- latex/coursemacros.sty is the shared preamble.
- Worksheets live in homework/<sheet>/ with the typeset .tex and handwritten/ beside it.
- Write-ups live in the actual homework document: a chapter's homework/ set or a worksheet under homework/. Bind the sitting with `board writeup use <set>` before the first add. A docs/<session>/writeup.tex is never the destination.

## Now

Card 0146 (23e-iii-induction-on-k-prime-factor) is newest. Their t0025-r38 page set up induction on $k$ (they wrote "n=1", meaning $k$) with strong hypothesis that every $\zeta^j$, $j<k$, $\gcd(j,n)=1$, is a root of $f$, then "I'm stuck". Credited the shape; fixed only the variable name ($k$, not $n$). Posed the step: take prime $p\mid k$, $j=k/p<k$ coprime to $n$, so $\zeta^j$ is a root of $f$; write $\zeta^k=(\zeta^j)^p$; (ii) makes $\zeta^j$ a primitive root with min poly $f$, so (d) applies and $p\nmid n$. They also asked to write up everything so far and forgot what (e) asks: card restated (e)'s bird's eye. 23(e)(i),(ii) now written into ch07-homework.tex as a `\textbf{(e)}` enumerate; formal PDF rebuilt.

Route after, do NOT state early: once (iii) closes, $\Phi_n\mid f$; both monic gives $f=\Phi_n$; then $\Phi_n$ irreducible, $[\QQ(\zeta_n):\QQ]=\varphi(n)$, and the 7(c) injection is a bijection by counting $\varphi(n)$. (e)'s write-up completes by extending the same `\textbf{(e)}` enumerate.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups here are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree.

## Done recently

- 0146 posed the (iii) step: induction on $k$, base $k=1$, step via prime $p\mid k$ and (d) at $\zeta^{k/p}$. Their t0025-r38 setup credited (variable name $k$, not $n$).
- 23(e)(i),(ii) transcribed into ch07-homework.tex as a new `\textbf{(e)}` enumerate (edited directly, marker-less); formal PDF rebuilt this turn.
- 23(e)(ii) closed 2026-12-08 (typed on the board): $f$ monic irreducible as $\zeta$'s min poly, $f(\alpha)=0$, so $f$ is $\alpha$'s min poly. Credited; card 0145.
- 23(d) closed on t0025-r33 (card 0140), typed into problem 23; both ch07 PDFs rebuilt.
- 23(c) typed (cards 0127-0132): $\Phi_8=x^4+1$, $\Phi_9=x^6+x^3+1$, $\Phi_{12}=x^4-x^2+1$, $\Phi_{15}=x^8-x^7+x^5-x^4+x^3-x+1$, $\Phi_{18}=x^6-x^3+1$.
- 23(a),(b)(i),(b)(ii),(b)(iii) typed earlier (0102,0104,0124,0125,0126).
- 13-22 all closed and typed (22(g) on t0019-r29, card 0089).
