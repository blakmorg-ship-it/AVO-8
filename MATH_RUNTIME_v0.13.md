# AVO Lang v0.13 — extended Q8.8 math runtime

## Scope

This milestone adds algorithmic implementations of `atan()`, `atan2()`, `log()`, `exp()`, and general runtime `pow()` while preserving the existing `sin()`, `cos()`, and `tan()` paths. All functions use signed Q8.8 values. No large lookup tables are introduced; the algorithms use ROM code, Q8.8 multiply/divide helpers, and conditional per-program scratch.

## Calling convention

The compiler passes operands through the existing shared math ABI:

| Address | Meaning |
|---|---|
| `0x9300–0x9301` | first Q8.8 operand (little-endian signed 16-bit) |
| `0x9302–0x9303` | second Q8.8 operand (little-endian signed 16-bit) |
| `0x9304–0x9305` | Q8.8 result |
| `0x93EF` | math status |
| `0x93F0–0x93F2` | common return trampoline and patched return address |

`atan`, `log`, and `exp` take one argument. `atan2(y, x)` takes two arguments in that order. `pow(base, exponent)` takes two arguments. `tan(x)` retains its existing `sin(x) / cos(x)` implementation.

## Function behavior

### `atan(x)` and `atan2(y, x)`

`atan` computes a compact Q8.8 approximation with range reduction: values whose magnitude is greater than one are mapped through the reciprocal identity, and the result is reconstructed around π/2. `atan2` compares input magnitudes, evaluates the smaller/larger ratio, then reconstructs the correct quadrant using the signs of both operands. This handles axes and all four quadrants without a trigonometric table.

`atan2(0, 0)` is undefined: it returns zero and sets `0x93EF` to `2`.

Validation: signed-range `atan` tests, `atan2` axes/quadrants/extreme values, and finite `tan` points. `atan2` and finite `tan` had maximum observed error of one raw Q8.8 LSB on the committed test grids.

### `log(x)`

The natural logarithm accepts strictly positive values. The input is normalized into a mantissa `m` in `[1, 2)` and an integer power-of-two exponent `k`, so `x = m * 2^k`. It uses:

`z = (m - 1) / (m + 1)`

`ln(m) ≈ 2 * (z + z^3/3 + z^5/5)`

and adds `k * ln(2)` with alternating raw Q8.8 constants `177` and `178` to represent `256 * ln(2)` without a large table.

For `x <= 0`, `log` returns zero and sets domain status `2`. On the committed positive-input grid, maximum absolute error is 3 raw Q8.8 LSB.

### `exp(x)`

`exp` reduces the argument as `x = k * ln(2) + r`, with `r` kept in a compact interval. It evaluates a short Taylor recurrence for `exp(r)` and then applies binary scaling by `2^k`. The implementation uses rounded Q8.8 multiply/divide operations and no large lookup table.

On the committed input grid, maximum absolute error is 22 raw Q8.8 LSB and maximum relative error is 0.1167%. Positive overflow saturates to `0x7FFF` and sets status `3`. Inputs below the tested underflow threshold return zero with status `0`.

### `pow(base, exponent)`

For a positive base, runtime power is computed as `exp(exponent * log(base))`; fractional exponents are supported. A negative base is accepted only when the Q8.8 exponent has a zero fractional byte (integer exponent); odd integer exponents produce a negative result. Negative bases with non-integral exponents return zero and set domain status `2`.

Special cases:

- `0^0` returns `1`.
- `0^positive` returns `0`.
- `0^negative` returns `0` and sets domain status `2`.
- Results outside the representable Q8.8 range saturate and set overflow status `3` for positive overflow. Negative-base overflow saturates to the negative endpoint.

The runtime checks the magnitude limit before multiplication/exponentiation to avoid passing a clearly overflowing product into `exp`. On the committed mixed integer/fractional test grid, maximum absolute error is 16 raw Q8.8 LSB.

## Status byte `0x93EF`

| Value | Meaning |
|---:|---|
| `0` | success (also used for underflow-to-zero) |
| `1` | divide by zero, including `tan` at a quantized cosine zero |
| `2` | domain error (`atan2(0,0)`, `log(x<=0)`, invalid `pow`) |
| `3` | positive overflow / saturated result |

Each relevant math entry clears status before evaluating a new operation. Programs can copy the status into a normal variable immediately after the call.

## Conditional SRAM workspace

- `0x9300–0x9354`: base arithmetic and math workspace, already used by the shared Q8.8 multiply/divide routines and `atan`.
- `0x9355–0x935D`: `atan2` magnitude/quadrant workspace; reserved only when `atan2` is referenced. This area can be shared with the numeric-print scratch because math calls complete before subsequent formatted output.
- `0x9374–0x93AF`: `log`/`exp`/`pow` intermediate values and saved state; reserved only when at least one of these functions is referenced.

The normal per-program allocator subtracts these reservations before placing user variables, arrays, function slots and compiler temporaries. Programs that do not use a math function do not reserve its additional workspace.

## ROM placement

Advanced math routines are split at safe call/return or unconditional-jump boundaries and best-fit placed into free ROM intervals after accounting for the actual Monitor Plus catalogue and the fixed runtime. The current section families include `ATAN_*`, `ATAN2_*`, `LOG`, `EXP`, and `POW_*`. The compiler stops with a clear placement error if a required section cannot fit into any remaining contiguous ROM hole. It does not emit overlapping sections.

The complete executable example `examples/math_v013_demo.prog` is built as a single-program image at `build/v013_math/firmware.hex`. Larger catalogues or additional program images can fragment the remaining intervals enough that a particular advanced-math section cannot fit; this is a ROM-layout constraint, not a reason to silently omit that function.

## Tests

- `tests/test_inverse_trig.py`: signed `atan` range, `atan2` quadrants/axes/extremes, `tan` finite points and `atan2(0,0)` status.
- `tests/test_extended_math.py`: all-six-function combined link, log precision/domain, exp precision/overflow/underflow, and mixed integer/fractional `pow` cases including negative bases and zero.
- `tests/test_math_firmware.py`: full `MATHV013` demo image, direct execution from ROM and Monitor Plus `DIR`/`RUN` path.

All validation in this milestone was performed in the included instruction-level emulator. The physical AVO-8 has not been tested as part of this milestone.