# APGI A0 verification report

2026-12-19 18:56:21 UTC · SIMULATION (no board) · A0 verification bench 1.0

**72 checks passed, 0 failed.**

| Experiment | Objective | Verdict | Checks |
| --- | --- | --- | --- |
| E0 DAC→ADC calibration | Characterise the analogue path so later deviations can be attributed | **PASS** | 11 pass, 0 fail |
| E1 Gaussian noise | Zero-mean excess surprise (TC-07) | **PASS** | 3 pass, 0 fail |
| E2 Positive and negative pulses | Sign symmetry (TC-09) | **PASS** | 5 pass, 0 fail |
| E3 Increasing variance | Precision adaptation | **PASS** | 9 pass, 0 fail |
| E4 Constant input | Threshold recovery | **PASS** | 6 pass, 0 fail |
| E5 Identical repeated stimulus | State-dependent ignition | **PASS** | 4 pass, 0 fail |
| E6 Forced ignition | Exactly-once reset (TC-12) | **PASS** | 8 pass, 0 fail |
| E7 Missing samples | Failure handling (TC-13) | **PASS** | 7 pass, 0 fail |
| E8 Frozen sensor | Precision bounds (TC-10) | **PASS** | 6 pass, 0 fail |
| E9 Variable integration step | Hazard invariance (TC-06) | **PASS** | 6 pass, 0 fail |
| E10 Long-duration operation | Numerical stability and timing | **PASS** | 7 pass, 0 fail |

Layers: **math** = implementation vs independent reference on the same measured ADC values (or an exact identity); **behaviour** = a property the core must show on real signals; **analog** = DAC→ADC path; **timing** = sample clock, link and host compute.

## E0 DAC→ADC calibration: Characterise the analogue path so later deviations can be attributed

Seed 100, 1650 samples, dt mode nominal. Parameter changes from the bench set: none.

| Layer | Check | Result | Value | Criterion |
| --- | --- | --- | --- | --- |
| math | seeded sequence reproduced | PASS | 1650 echoed DAC code pairs vs the host's replay of seed 100 | every code identical (bench_gen.h == bench_gen.py) |
| timing | link | info | 0 unplanned losses, 0 overruns | informational |
| analog | A0→A2 gain | PASS | 0.9961 | 0.9 to 1.1 ADC code per DAC code |
| analog | A0→A2 offset | PASS | +5.6 codes | \|offset\| ≤ 100 codes |
| analog | A0→A2 linearity | PASS | R² 0.999999, INL 1.7 codes | R² ≥ 0.9995 over codes 256..3840 |
| analog | A0→A2 noise | PASS | SD 1.37 codes | ≤ 6 codes (wiring sanity) |
| analog | A0→A2 crosstalk | PASS | +0.0015 | \|slope\| ≤ 0.01 code/code |
| analog | A0→A2 rails | info | code 0 reads 58, code 4095 reads 4028 | informational (DAC output buffer range) |
| analog | A1→A3 gain | PASS | 1.003 | 0.9 to 1.1 ADC code per DAC code |
| analog | A1→A3 offset | PASS | -1.3 codes | \|offset\| ≤ 100 codes |
| analog | A1→A3 linearity | PASS | R² 1.000000, INL 1.3 codes | R² ≥ 0.9995 over codes 256..3840 |
| analog | A1→A3 noise | PASS | SD 1.27 codes | ≤ 6 codes (wiring sanity) |
| analog | A1→A3 crosstalk | PASS | +0.0015 | \|slope\| ≤ 0.01 code/code |
| analog | A1→A3 rails | info | code 0 reads 52, code 4095 reads 4049 | informational (DAC output buffer range) |

**How to read this:** Every later experiment feeds the measured codes to both models, so these analogue errors cannot cause a math-layer failure; they only appear in the 'analogue effect' lines.

![E0](E0.png)

## E1 Gaussian noise: Zero-mean excess surprise (TC-07)

Seed 101, 7000 samples, dt mode nominal. Parameter changes from the bench set: none.

| Layer | Check | Result | Value | Criterion |
| --- | --- | --- | --- | --- |
| math | seeded sequence reproduced | PASS | 7000 echoed DAC code pairs vs the host's replay of seed 101 | every code identical (bench_gen.h == bench_gen.py) |
| math | TC-04 implementation = reference (measured inputs) | PASS | 0 violations, 0 ignition mismatches over 7000 samples × 14 variables; worst S_inst at 0.04% of tolerance (\|Δ\| 3.6e-15) | \|a - ref\| <= 1e-12 + 1e-09*\|ref\| (SSOT TC-18) everywhere, identical B |
| analog | analogue effect on the model | info | max \|S(measured) − S(commanded)\| 0.0565; ignitions 6 vs 6 | informational: what the DAC→ADC path changes, separate from the math layer |
| analog | ADC residual after E0 calibration | info | RMS A2 1.56, A3 1.54 codes | informational |
| timing | link | info | 0 unplanned losses, 0 overruns | informational |
| behaviour | TC-07 mean S_inst (measured input) | PASS | +0.0119 (SE 0.0102) | \|mean\| ≤ 4·SE + 0.02 = 0.0609 |
| math | mean S_inst on commanded codes | info | +0.0118 (SE 0.0102) | informational: same statistic without the analogue path |
| behaviour | TC-14 operating point | info | γθ₀ 4.650, floor 0.0095, baseline 0.095/s predicted; observed 0.067/s (4 in 60 s) | informational (observed includes noise in S) |

![E1](E1.png)

## E2 Positive and negative pulses: Sign symmetry (TC-09)

Seed 102, 7000 samples, dt mode nominal. Parameter changes from the bench set: none.

| Layer | Check | Result | Value | Criterion |
| --- | --- | --- | --- | --- |
| math | seeded sequence reproduced | PASS | 7000 echoed DAC code pairs vs the host's replay of seed 102 | every code identical (bench_gen.h == bench_gen.py) |
| math | TC-04 implementation = reference (measured inputs) | PASS | 0 violations, 0 ignition mismatches over 7000 samples × 14 variables; worst S at 0.018% of tolerance (\|Δ\| 3.7e-16) | \|a - ref\| <= 1e-12 + 1e-09*\|ref\| (SSOT TC-18) everywhere, identical B |
| analog | analogue effect on the model | info | max \|S(measured) − S(commanded)\| 0.00524; ignitions 4 vs 4 | informational: what the DAC→ADC path changes, separate from the math layer |
| analog | ADC residual after E0 calibration | info | RMS A2 1.55, A3 1.61 codes | informational |
| timing | link | info | 0 unplanned losses, 0 overruns | informational |
| math | TC-09 exact sign symmetry (x → −x) | PASS | max ΔS_inst 0.0e+00, max \|z+z'\| 0.0e+00, ΔB 0 | identical trajectory (≤ 1e-12, same ignitions) |
| behaviour | TC-09 + vs − pulses (measured) | PASS | mean S_inst in pulse + 0.7593 vs − 0.7939 (n=30/30), Δ -0.0345, SE 0.0938 | \|Δ\| ≤ max(4·SE, 5% of mean) = 0.3753 |
| analog | asymmetry added by the DAC→ADC path | PASS | Δ measured -0.0345 vs Δ commanded -0.0346: path adds +0.0001 | \|added\| ≤ 2% of mean = 0.0155 |

![E2](E2.png)

## E3 Increasing variance: Precision adaptation

Seed 103, 13500 samples, dt mode nominal. Parameter changes from the bench set: none.

| Layer | Check | Result | Value | Criterion |
| --- | --- | --- | --- | --- |
| math | seeded sequence reproduced | PASS | 13500 echoed DAC code pairs vs the host's replay of seed 103 | every code identical (bench_gen.h == bench_gen.py) |
| math | TC-04 implementation = reference (measured inputs) | PASS | 0 violations, 0 ignition mismatches over 13500 samples × 14 variables; worst S_inst at 0.059% of tolerance (\|Δ\| 1.1e-14) | \|a - ref\| <= 1e-12 + 1e-09*\|ref\| (SSOT TC-18) everywhere, identical B |
| analog | analogue effect on the model | info | max \|S(measured) − S(commanded)\| 0.16; ignitions 13 vs 14 | informational: what the DAC→ADC path changes, separate from the math layer |
| analog | ADC residual after E0 calibration | info | RMS A2 1.55, A3 1.62 codes | informational |
| timing | link | info | 0 unplanned losses, 0 overruns | informational |
| behaviour | Π_e tracks variance, SD 100 codes | PASS | median Π_e 3.755 vs 1/var(measured) 3.968 (commanded 4.000) | within ±20% of 1/var of the measured input |
| behaviour | Π_e tracks variance, SD 200 codes | PASS | median Π_e 1.030 vs 1/var(measured) 1.029 (commanded 1.000) | within ±20% of 1/var of the measured input |
| behaviour | Π_e tracks variance, SD 400 codes | PASS | median Π_e 0.246 vs 1/var(measured) 0.246 (commanded 0.250) | within ±20% of 1/var of the measured input |
| behaviour | Π_e tracks variance, SD 600 codes | PASS | median Π_e 0.119 vs 1/var(measured) 0.114 (commanded 0.111) | within ±20% of 1/var of the measured input |
| behaviour | Π_e tracks variance, SD 300 codes | PASS | median Π_e 0.419 vs 1/var(measured) 0.452 (commanded 0.444) | within ±20% of 1/var of the measured input |
| behaviour | Π_e ordering follows the variance steps | PASS | 3.755 > 1.030 > 0.246 > 0.119 < 0.419 | strictly monotone with SD |
| behaviour | TC-10 precision inside clamp | PASS | range 0.111..3.935 | [Π_min, Π_max] = [0.1, 10] |

![E3](E3.png)

## E4 Constant input: Threshold recovery

Seed 104, 5800 samples, dt mode nominal. Parameter changes from the bench set: none.

| Layer | Check | Result | Value | Criterion |
| --- | --- | --- | --- | --- |
| math | seeded sequence reproduced | PASS | 5800 echoed DAC code pairs vs the host's replay of seed 104 | every code identical (bench_gen.h == bench_gen.py) |
| math | TC-04 implementation = reference (measured inputs) | PASS | 0 violations, 0 ignition mismatches over 5800 samples × 14 variables; worst S at 2.6% of tolerance (\|Δ\| 4.5e-13) | \|a - ref\| <= 1e-12 + 1e-09*\|ref\| (SSOT TC-18) everywhere, identical B |
| analog | analogue effect on the model | info | max \|S(measured) − S(commanded)\| 18.8; ignitions 35 vs 21 | informational: what the DAC→ADC path changes, separate from the math layer |
| analog | ADC residual after E0 calibration | info | RMS A2 1.53, A3 1.58 codes | informational |
| timing | link | info | 0 unplanned losses, 0 overruns | informational |
| behaviour | θ was raised before the constant phase | PASS | θ = 3.494 (θ₀ 0.62) | θ − θ₀ ≥ 0.5 after forced ignitions |
| math | recovery time constant (measured run) | PASS | τ_fit 10 s from 5 ignition-free stretches | τ_θ = 10.0 s ± 1% |
| behaviour | threshold recovers under constant input (commanded codes) | PASS | 0 ignitions; θ_end 0.67264 = θ₀ + 1.83% of the excess (pure decay 0.67264) | no ignitions, exact τ_θ decay, ≤ 5% excess left after 40 s |
| analog | same phase on the measured ADC values | info | 14 ignitions; θ_end 1.7919 (41% of the excess left); Π_e median 6.27, at Π_max on 44% of steps | informational: ADC noise on a constant DAC is standardised to unit z and amplified up to Π_max/Π̄ (see notes) |
| behaviour | θ never below θ_floor | PASS | min θ 0.6200 | θ ≥ θ_floor = 0 |

**How to read this:** The pass/fail recovery check uses the commanded DAC codes, which are exactly constant. On the measured codes the same phase is not constant: the ADC still sees 1 to 2 codes of noise. EQ-STD-1 rescales that noise to unit z, and because its variance is tiny, Π = 1/Σ climbs to Π_max = 10, so Π_rel amplifies it tenfold and ignitions keep firing. This is the model doing what its equations say with a real sensor; it argues for declaring a sensor noise floor (or a calibrated Π̄) in any hardware protocol.

![E4](E4.png)

## E5 Identical repeated stimulus: State-dependent ignition

Seed 105, 19000 samples, dt mode nominal. Parameter changes from the bench set: none.

| Layer | Check | Result | Value | Criterion |
| --- | --- | --- | --- | --- |
| math | seeded sequence reproduced | PASS | 19000 echoed DAC code pairs vs the host's replay of seed 105 | every code identical (bench_gen.h == bench_gen.py) |
| math | TC-04 implementation = reference (measured inputs) | PASS | 0 violations, 0 ignition mismatches over 19000 samples × 14 variables; worst S_inst at 0.029% of tolerance (\|Δ\| 5.2e-14) | \|a - ref\| <= 1e-12 + 1e-09*\|ref\| (SSOT TC-18) everywhere, identical B |
| analog | analogue effect on the model | info | max \|S(measured) − S(commanded)\| 0.00552; ignitions 38 vs 38 | informational: what the DAC→ADC path changes, separate from the math layer |
| analog | ADC residual after E0 calibration | info | RMS A2 1.59, A3 1.62 codes | informational |
| timing | link | info | 0 unplanned losses, 0 overruns | informational |
| behaviour | identical stimulus, state-dependent P(hit) | PASS | Spearman ρ(θ_eff at onset, P_hit) = -0.636, permutation p = 0.0002, 60 pulses | ρ ≤ −0.5 and p < 0.01 (P_hit = 1 − exp(−r_max·Σ B_t·dt), EQ-OBS-1) |
| behaviour | P_hit by state | PASS | mean P_hit 0.227 when θ_eff ≤ 0.99 vs 0.097 above | lower when θ_eff is higher |
| behaviour | observed ignitions by state | info | 0.30 vs 0.10 (n = 30/30); the same 900-code, 20-sample step on both channels every time | informational (single draws per pulse) |

![E5](E5.png)

## E6 Forced ignition: Exactly-once reset (TC-12)

Seed 106, 7000 samples, dt mode nominal. Parameter changes from the bench set: {'delta_ref': 0.2}.

| Layer | Check | Result | Value | Criterion |
| --- | --- | --- | --- | --- |
| math | seeded sequence reproduced | PASS | 7000 echoed DAC code pairs vs the host's replay of seed 106 | every code identical (bench_gen.h == bench_gen.py) |
| math | TC-04 implementation = reference (measured inputs) | PASS | 0 violations, 0 ignition mismatches over 7000 samples × 14 variables; worst S_inst at 0.033% of tolerance (\|Δ\| 1.8e-15) | \|a - ref\| <= 1e-12 + 1e-09*\|ref\| (SSOT TC-18) everywhere, identical B |
| analog | analogue effect on the model | info | max \|S(measured) − S(commanded)\| 0.00604; ignitions 42 vs 42 | informational: what the DAC→ADC path changes, separate from the math layer |
| analog | ADC residual after E0 calibration | info | RMS A2 1.55, A3 1.57 codes | informational |
| timing | link | info | 0 unplanned losses, 0 overruns | informational |
| behaviour | every forced draw ignited | PASS | 40/40 | u = 0 forces B = 1 |
| math | TC-12 exactly once (implementation) | PASS | 42 ignitions: one δ_reset 42, one δ_ref 42, one ρ_retain 42 | every ignition explained by exactly 1 application of each (0 and 2 rejected) |
| math | no reset without ignition (implementation) | PASS | 0 unexplained non-ignition steps | 0 |
| math | TC-12 exactly once (reference) | PASS | 42 ignitions: one δ_reset 42, one δ_ref 42, one ρ_retain 42 | every ignition explained by exactly 1 application of each (0 and 2 rejected) |
| math | no reset without ignition (reference) | PASS | 0 unexplained non-ignition steps | 0 |
| math | TC-11 θ_eff is read-out only | PASS | max \|θ_eff − θ − r\| 2.2e-16; θ updates explained without r (above) | θ_eff = θ + r(t) here, and θ never absorbs r or θ_eff |

![E6](E6.png)

## E7 Missing samples: Failure handling (TC-13)

Seed 107, 7000 samples, dt mode nominal. Parameter changes from the bench set: none.

| Layer | Check | Result | Value | Criterion |
| --- | --- | --- | --- | --- |
| math | seeded sequence reproduced | PASS | 6750 echoed DAC code pairs vs the host's replay of seed 107 | every code identical (bench_gen.h == bench_gen.py) |
| math | TC-04 implementation = reference (measured inputs) | PASS | 0 violations, 0 ignition mismatches over 6750 samples × 14 variables; worst S_inst at 0.054% of tolerance (\|Δ\| 2.2e-15) | \|a - ref\| <= 1e-12 + 1e-09*\|ref\| (SSOT TC-18) everywhere, identical B |
| analog | analogue effect on the model | info | max \|S(measured) − S(commanded)\| 1.64; ignitions 6 vs 6 | informational: what the DAC→ADC path changes, separate from the math layer |
| analog | ADC residual after E0 calibration | info | RMS A2 1.54, A3 1.57 codes | informational |
| timing | link | info | 0 unplanned losses, 0 overruns | informational |
| behaviour | every injected gap detected | PASS | 250/250 planned samples missing, in 52 gaps | all planned gaps found by index |
| timing | no unplanned losses | PASS | 0 unplanned | 0 (else: link loss, reported separately) |
| math | TC-13 missing sample rejected (implementation) | PASS | 250 NaN steps rejected, state unchanged: True | NaN input raises; state identical before/after |
| math | TC-13 missing sample rejected (reference) | PASS | 250 rejected | NonFiniteInputError on every missing sample |
| math | agreement right after each gap | PASS | 51 first-samples-after-gap inside the TC-04 match | TC-04 holds through gaps |

![E7](E7.png)

## E8 Frozen sensor: Precision bounds (TC-10)

Seed 108, 7500 samples, dt mode nominal. Parameter changes from the bench set: none.

| Layer | Check | Result | Value | Criterion |
| --- | --- | --- | --- | --- |
| math | seeded sequence reproduced | PASS | 7500 echoed DAC code pairs vs the host's replay of seed 108 | every code identical (bench_gen.h == bench_gen.py) |
| math | TC-04 implementation = reference (measured inputs) | PASS | 0 violations, 0 ignition mismatches over 7500 samples × 14 variables; worst S at 0.04% of tolerance (\|Δ\| 3.4e-15) | \|a - ref\| <= 1e-12 + 1e-09*\|ref\| (SSOT TC-18) everywhere, identical B |
| analog | analogue effect on the model | info | max \|S(measured) − S(commanded)\| 1.89e+07; ignitions 12 vs 4 | informational: what the DAC→ADC path changes, separate from the math layer |
| analog | ADC residual after E0 calibration | info | RMS A2 1.56, A3 1.56 codes | informational |
| timing | link | info | 0 unplanned losses, 0 overruns | informational |
| behaviour | TC-10 precision bounds | PASS | Π_e 0.944..10.000, Π_i 0.924..1.030 | both inside [0.1, 10] at every step |
| behaviour | clamp engages on the frozen channel | PASS | Π_e at Π_max on 54% of frozen steps | ≥ 30% (Σ_e decays with T_e = 5 s) |
| behaviour | S_inst bounded below | PASS | min -8.777 | ≥ −(Π_max/Π̄ₑ + Π_max/Π̄ᵢ)·m₀ = -15.958 |
| math | TC-13 all states finite | PASS | True | no NaN/Inf from a zero-variance window |
| behaviour | ignitions in the settled frozen phase | info | 0 | informational (drive is negative) |
| behaviour | first samples after unfreezing | info | max \|z_e\| 5.75e+07, max S 1.89e+07 | informational: σ_ref ≈ 0 makes z ≈ ε/ε_stab; finite, but large (see notes) |

**How to read this:** After a frozen stretch the reference window has σ_ref ≈ 0, so the first new sample gives z ≈ ε/ε_stab (order 10⁷ to 10⁸). The core stays finite and both implementations agree, but S jumps by the same order. ε_stab is a division guard, not a scale; a protocol that can see stuck sensors should gate them before standardisation.

![E8](E8.png)

## E9 Variable integration step: Hazard invariance (TC-06)

Seed 109, 19000 samples, dt mode measured. Parameter changes from the bench set: {'delta_reset': 0.0}.

| Layer | Check | Result | Value | Criterion |
| --- | --- | --- | --- | --- |
| math | seeded sequence reproduced | PASS | 19000 echoed DAC code pairs vs the host's replay of seed 109 | every code identical (bench_gen.h == bench_gen.py) |
| math | TC-04 implementation = reference (measured inputs) | PASS | 0 violations, 0 ignition mismatches over 19000 samples × 14 variables; worst S_inst at 0.044% of tolerance (\|Δ\| 5.8e-15) | \|a - ref\| <= 1e-12 + 1e-09*\|ref\| (SSOT TC-18) everywhere, identical B |
| analog | analogue effect on the model | info | max \|S(measured) − S(commanded)\| 0.00609; ignitions 20 vs 21 | informational: what the DAC→ADC path changes, separate from the math layer |
| analog | ADC residual after E0 calibration | info | RMS A2 1.53, A3 1.59 codes | informational |
| timing | link | info | 0 unplanned losses, 0 overruns | informational |
| timing | EQ-STEP-1 for every measured dt | PASS | dt 4.96..20.04 ms | dt ≤ min(τ_S, τ_θ, T)/10 = 30 ms |
| math | TC-06 hazard sampler: P(≥1 ignition per 2 s window) | PASS | 5 ms 0.2069 / 10 ms 0.2072 / 20 ms 0.2074 (spread ×1.0020) | same measured propensity resampled at 5/10/20 ms: spread ≤ ×1.03 |
| math | TC-06 hazard sampler: expected ignitions per window | PASS | 5 ms 0.2938 / 10 ms 0.2928 / 20 ms 0.2899 | spread ≤ ×1.03 |
| math | TC-06 negative control: per-step Bernoulli(B_t) | PASS | 5 ms 5.907 / 10 ms 2.958 / 20 ms 1.479 expected ignitions (×3.99) | not dt-invariant: 5 ms / 20 ms ≥ 3 (ideal 4) |
| behaviour | full model on the measured signal: P_hit per window | info | 5 ms 0.165 / 10 ms 0.194 / 20 ms 0.205 / 10±3 ms 0.191 | informational: see the S noise line below |
| behaviour | baseline SD of S by step size | info | 5 ms 0.066 / 10 ms 0.090 / 20 ms 0.117 / 10±3 ms 0.085 | informational: per-sample white input gives Var(S) ∝ λ ∝ dt (a property of the input, not the sampler) |
| behaviour | observed ignition fraction per window | info | 5 ms 0.24 (n=17) / 10 ms 0.18 (n=17) / 20 ms 0.18 (n=17) / 10±3 ms 0.24 (n=17) | informational |

**How to read this:** The sampler checks resample one measured propensity trajectory, so they isolate EQ-HAZARD-1. The full model at different dt is not expected to match exactly: the bench input is white per sample, so the variance of S scales with λ ≈ dt/τ_S (the baseline SD line shows the square-root law), and more S noise means more threshold crossings.

![E9](E9.png)

## E10 Long-duration operation: Numerical stability and timing

Seed 110, 61000 samples, dt mode nominal. Parameter changes from the bench set: none.

| Layer | Check | Result | Value | Criterion |
| --- | --- | --- | --- | --- |
| math | seeded sequence reproduced | PASS | 61000 echoed DAC code pairs vs the host's replay of seed 110 | every code identical (bench_gen.h == bench_gen.py) |
| math | TC-04 implementation = reference (measured inputs) | PASS | 0 violations, 0 ignition mismatches over 61000 samples × 14 variables; worst S_inst at 0.04% of tolerance (\|Δ\| 2.7e-15) | \|a - ref\| <= 1e-12 + 1e-09*\|ref\| (SSOT TC-18) everywhere, identical B |
| analog | analogue effect on the model | info | max \|S(measured) − S(commanded)\| 0.0064; ignitions 39 vs 39 | informational: what the DAC→ADC path changes, separate from the math layer |
| analog | ADC residual after E0 calibration | info | RMS A2 1.56, A3 1.59 codes | informational |
| timing | link | info | 0 unplanned losses, 0 overruns | informational |
| math | no error growth over the run | PASS | max \|impl − ref\| / SD: first 10% 2.7e-14, last 10% 1.7e-14 | last ≤ 10× first |
| timing | sample clock | PASS | \|interval − 10 ms\|: p99 31 µs, max 51 µs; overruns 0 | p99 ≤ 500 µs, 0 overruns |
| timing | link losses | PASS | 0 of 61000 samples | 0 |
| timing | host compute per step (implementation) | PASS | median 5 µs, p99 129 µs, max 183 µs | p99 < 20% of the 10 ms period |
| timing | duration | info | 10.2 min of MCU time, 0.0 min wall | informational |
| math | TC-13 finite and θ ≥ θ_floor throughout | PASS | True | no NaN/Inf, θ ≥ 0 |

![E10](E10.png)

## Provenance

- created: 2026-12-19 18:56:21 UTC
- mode: SIMULATION (no board)
- firmware: simulated MCU
- host: vm x86_64 Python 3.13.18 numpy 2.5.5
- apgi_ref_sha256: 3bf6e598875616db
- apgi_impl_sha256: ba2d33ab2a82b810
- tolerance: |a - ref| <= 1e-12 + 1e-09*|ref| (SSOT TC-18)
- input_map: x = (code − 2048) / 200
- bench_params: {"theta0": 0.62, "tau_theta": 10.0, "delta_reset": 0.2, "gamma_sig": 7.5, "r_max": 10.0}
- package_sha256: 294630461d56566781b06e72671dcb5e863e71dfc567200746be60ca00d7efe7
- board_core: unknown: firmware built without APGI_CORE_VERSION (record the IDE's arduino:zephyr version by hand)
- board_zephyr: unknown
- firmware_built: unknown
- board_serial: unknown (no device-tree serial-number: not a UNO Q?)
- board_model: unknown
- os_image: Ubuntu 24.04.5 LTS
- kernel: 6.18.44-fc-v3140
