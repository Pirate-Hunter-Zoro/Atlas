# Math Explorations

## Where things are

- The book is A Course in Galois Theory; chapters.tsv lists its chapters. Each is chapters/chNN-slug/ with notes/, homework/ and handwritten/; reading/ (the excerpt) and textbook/ stay out of git.
- latex/coursemacros.sty is the shared preamble.
- Worksheets live in homework/<sheet>/ with the typeset .tex and handwritten/ beside it.
- Write-ups live in the actual homework document: a chapter's homework/ set or a worksheet under homework/. Bind the sitting with `board writeup use <set>` before the first add. A docs/<session>/writeup.tex is never the destination.

## Now

Card 0140 (23d-closed-pose-e-first) is newest. Part (d) is closed and typed into problem 23's solution environment; both ch07 PDFs rebuilt 18:48. In (d) they showed $\zeta^p$ primitive, then $f\mid g(x^p)$ under the contradiction $\zeta^p$ root of $g$, reduced to $\bar f\mid\bar g^{\,p}$, used $\gcd(\bar f,\bar g)=1$ to get $\bar f\mid1$, so $\bar f$ constant, contradicting $f$ monic of positive degree ($\zeta_n\notin\QQ$). One slip said: they wrote "degree $n$"; it is positive, not $n$, and positive is all (d) needs.

Now on (e), posed with first ask: prove $f\mid\Phi_n$ (from $\Phi_n(\zeta)=0$ and $f=m_\zeta$). Route after, do NOT state early: (ii) every root of $f$ is primitive with minimal polynomial $f$, so (d) applies to each root in place of $\zeta$; (iii) iterate over the prime factors of any $k$ coprime to $n$, so every primitive root is a root of $f$, hence $\Phi_n\mid f$; (iv) both monic gives $f=\Phi_n$, irreducible, $[\QQ(\zeta_n):\QQ]=\varphi(n)$; (v) both sides of 7(c) have $\varphi(n)$ elements, so the injection is a bijection.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups here are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree.

## Done recently

- 23(d) closed on t0025-r33 (card 0140), typed into problem 23's solution env; both ch07 PDFs rebuilt 18:48. Said: their "degree $n$" is really positive degree.
- 23(c) typed (cards 0127-0132): $\Phi_8=x^4+1$, $\Phi_9=x^6+x^3+1$, $\Phi_{12}=x^4-x^2+1$, $\Phi_{15}=x^8-x^7+x^5-x^4+x^3-x+1$, $\Phi_{18}=x^6-x^3+1$.
- 23(a),(b)(i),(b)(ii),(b)(iii) typed earlier (0102,0104,0124,0125,0126).
- 13-22 all closed and typed under labels 20,21,22 (22(g) on t0019-r29, card 0089).
