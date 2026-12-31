# One brightness for effects and steady colors

[Six Home Assistant tests](test_effects.py) ran with a simulated bulb on Core 2026.12.4. Each starts at 80% in warm white.

- No slider edit → stopping Spectrum should restore 80%.
- Set the slider to 20% → the running effect, the next effect and the steady color should all use that setting.
- Turn the lamp off and on → the effect should stay off.

## Updated PR · [6ed097d](https://github.com/thelegy/ha-lightflow/commit/6ed097dc43ac9e910490034eaf9e0010b6599d03)

```text
============================= test session starts ==============================
collecting ... collected 6 items

tests/test_effects.py::test_only_the_bulb_changes_color_during_spectrum PASSED [ 16%]
tests/test_effects.py::test_no_slider_edit_restores_the_original_80_percent PASSED [ 33%]
tests/test_effects.py::test_slider_scales_the_current_effect_and_the_next_one PASSED [ 50%]
tests/test_effects.py::test_stopping_after_dimming_keeps_20_percent_for_steady_colors PASSED [ 66%]
tests/test_effects.py::test_powering_the_lamp_back_on_keeps_the_effect_off PASSED [ 83%]
tests/test_effects.py::test_stopping_during_the_fade_does_not_flash_the_old_brightness PASSED [100%]

============================== 6 passed in 7.00s ===============================
```

## Previous PR revision · [4fdcda8](https://github.com/thelegy/ha-lightflow/commit/4fdcda84ffaed96af562d3897831f40d49f434b7)

```text
============================= test session starts ==============================
collecting ... collected 6 items

tests/test_effects.py::test_only_the_bulb_changes_color_during_spectrum PASSED [ 16%]
tests/test_effects.py::test_no_slider_edit_restores_the_original_80_percent PASSED [ 33%]
tests/test_effects.py::test_slider_scales_the_current_effect_and_the_next_one PASSED [ 50%]
tests/test_effects.py::test_stopping_after_dimming_keeps_20_percent_for_steady_colors FAILED [ 66%]
tests/test_effects.py::test_powering_the_lamp_back_on_keeps_the_effect_off PASSED [ 83%]
tests/test_effects.py::test_stopping_during_the_fade_does_not_flash_the_old_brightness FAILED [100%]

=================================== FAILURES ===================================
________ test_stopping_after_dimming_keeps_20_percent_for_steady_colors ________
tests/test_effects.py:64: in test_stopping_after_dimming_keeps_20_percent_for_steady_colors
    assert round(bulb["brightness"] * 100 / 255) == 20
E   assert 80 == 20
E    +  where 80 = round(((204 * 100) / 255))
_______ test_stopping_during_the_fade_does_not_flash_the_old_brightness ________
tests/test_effects.py:82: in test_stopping_during_the_fade_does_not_flash_the_old_brightness
    assert virtual["brightness"] == 51
E   assert 204 == 51
=========================== short test summary info ============================
FAILED tests/test_effects.py::test_stopping_after_dimming_keeps_20_percent_for_steady_colors - assert 80 == 20
 +  where 80 = round(((204 * 100) / 255))
FAILED tests/test_effects.py::test_stopping_during_the_fade_does_not_flash_the_old_brightness - assert 204 == 51
========================= 2 failed, 4 passed in 7.09s ==========================
```

## Main · [4639b18](https://github.com/thelegy/ha-lightflow/commit/4639b18004c444adc5b297fd75bf38a48a76e7b9)

```text
============================= test session starts ==============================
collecting ... collected 6 items

tests/test_effects.py::test_only_the_bulb_changes_color_during_spectrum PASSED [ 16%]
tests/test_effects.py::test_no_slider_edit_restores_the_original_80_percent PASSED [ 33%]
tests/test_effects.py::test_slider_scales_the_current_effect_and_the_next_one FAILED [ 50%]
tests/test_effects.py::test_stopping_after_dimming_keeps_20_percent_for_steady_colors PASSED [ 66%]
tests/test_effects.py::test_powering_the_lamp_back_on_keeps_the_effect_off FAILED [ 83%]
tests/test_effects.py::test_stopping_during_the_fade_does_not_flash_the_old_brightness FAILED [100%]

=================================== FAILURES ===================================
____________ test_slider_scales_the_current_effect_and_the_next_one ____________
tests/test_effects.py:54: in test_slider_scales_the_current_effect_and_the_next_one
    assert 0 < bulb["brightness"] < 51
E   assert 51 < 51
_____________ test_powering_the_lamp_back_on_keeps_the_effect_off ______________
tests/test_effects.py:74: in test_powering_the_lamp_back_on_keeps_the_effect_off
    assert virtual["effect"] == "off"
E   AssertionError: assert 'breathe' == 'off'
E     
E     - off
E     + breathe
_______ test_stopping_during_the_fade_does_not_flash_the_old_brightness ________
tests/test_effects.py:83: in test_stopping_during_the_fade_does_not_flash_the_old_brightness
    assert bulb["brightness"] == 51
E   assert 53 == 51
=========================== short test summary info ============================
FAILED tests/test_effects.py::test_slider_scales_the_current_effect_and_the_next_one - assert 51 < 51
FAILED tests/test_effects.py::test_powering_the_lamp_back_on_keeps_the_effect_off - AssertionError: assert 'breathe' == 'off'
  
  - off
  + breathe
FAILED tests/test_effects.py::test_stopping_during_the_fade_does_not_flash_the_old_brightness - assert 53 == 51
========================= 3 failed, 3 passed in 7.08s ==========================
```

