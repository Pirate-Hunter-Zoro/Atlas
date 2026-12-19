# Math Explorations

## Where things are

- The book is A Course in Galois Theory; chapters.tsv lists its chapters. Each is chapters/chNN-slug/ with notes/, homework/ and handwritten/; reading/ (the excerpt) and textbook/ stay out of git.
- latex/coursemacros.sty is the shared preamble.
- Worksheets live in homework/<sheet>/ with the typeset .tex and handwritten/ beside it.
- Write-ups live in the actual homework document: a chapter's homework/ set or a worksheet under homework/. Bind the sitting with `board writeup use <set>` before the first add. A docs/<session>/writeup.tex is never the destination.

## Now

Chapter 08's sheet is Galois Theory at Work (Problems 24-31), all posed in `ch08-homework.tex`; 08.1 stays written up. Problem 24 holds (a), (b), the first conclusion of (c), the mod-3 case of (d), and the order part of (e), $\operatorname{ord}(\operatorname{Frob}_p)=f$. The order page has now been transcribed into 24(e)'s solution region in `ch08-homework.tex` (the splitting sentence is marked not yet done). The remaining eight cases of (d) and the rest of (c) stay skipped/set aside as noted in the write-up. The one open rung is 24(e)'s splitting implication: card 0191 asked what condition on $f$ makes $\bar\Phi_n$ split into linear factors, then to finish using $\operatorname{ord}(\operatorname{Frob}_p)=f$. Once agreed, add that sentence to 24(e) and move to 25(a), posed earlier in card 0180 and still unanswered (Frob_q fixes sqrt(p*) iff q is a square mod p), then 25(b)-(d), then Problems 26-31. Verified factorizations: Phi8 mod 3 = (x^2+x+2)(x^2+2x+2), mod 5 = (x^2+2)(x^2+3), mod 7 = (x^2+3x+1)(x^2+4x+1), mod 17 = (x+2)(x+8)(x+9)(x+15); Phi12 mod 5 = (x^2+2x+4)(x^2+3x+4), mod 7 = (x^2+2)(x^2+4), mod 13 = (x+2)(x+6)(x+7)(x+11); Phi5 mod 2 irreducible quartic, mod 11 = (x+2)(x+6)(x+7)(x+8). Sheet prints (p/q) in 25(a),(d); actual condition is (q/p)=1.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` finds no solution region there and `board writeup add` would duplicate. Write-ups there are edited directly in the `\begin{solution}` block and rebuilt with `board writeup build`; done that way for (d). A marker-aware `writeup add` waits for a worktree. In `ch08-homework.tex` the marker regions are present and `writeup add` works.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups there are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree. Write up (e) only once its whole statement is proved (after (iv)/(v)), never a rung.

## Open decisions

The ch07 accessible file uses `\begin{solution}` environments, not `% ===== SOLUTION` markers, so `board writeup` reports "no solution region" and `board writeup add` would insert a duplicate marker block beside the existing solution. Write-ups here are made by editing the `\begin{solution}` block directly, then running `board writeup build` (regenerates the formal copy). Done this way for (d). A marker-aware `writeup add` waits for a worktree.

## Done recently

- 0187: student moved on to 24(e); posed 24(e) in full and asked for Frob_p^k(zeta_n) and when Frob_p^k is the identity.
- 0185: credited mod-3 Phi_8 irreducibility; posed Phi_8 mod 5 coefficient system (f=2, predicted two quadratics).
- 0184: verified student's (x^2+x+2)(x^2+2x+2) over F_3; asked for evaluations at 0,1,2.
- 0183: credited the count 2 and the rejected cubic-times-linear product; asked to set the monic-quadratic ansatz for x^4+1 over F_3 and report the x^3 coefficient equation.
- 0182: credited f=2 and asked for the predicted factor count and degree, then the factorization.
- 0181: student redirected from 25 to 24(d) and reaffirmed skipping the rest of 24(c); posed 24(d).
- 0180: reported 24's written-up parts; posed 25 and asked 25(a): Frob_q fixes sqrt(p*) iff q is a square mod p.
- 0179: re-posed 24(c) in full and repeated the order-of-alpha question.
- 0178: wrote the proved first conclusion of 24(c) into ch08-homework.tex and repeated the order-of-alpha question.
- 0176-0177: squeezed f=d, got F_p(zeta)=F_{p^f}, showed alpha has exact order n.
- 0166-0175: posed and closed 24(a),(b); established 24(c)'s F_p(zeta)=F_{p^f}.
- 0163-0165: closed 08.1, posed the assigned sheet 24-31.
- 0150 and earlier: ch07 13-23 complete and typed; 08.1 completed.
