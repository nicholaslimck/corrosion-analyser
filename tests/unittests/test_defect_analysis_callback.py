"""
Tests for the analysis page's callbacks.

The callback functions are plain functions once the decorator has registered them, so
they can be called directly: this covers the interface glue that the unit tests above
it cannot reach, including the arity of the multi-output return.
"""
import json

import pytest
from dash import no_update

import src.app  # noqa: F401 - instantiates the Dash app so page callbacks can register
from src.pages.defect_analysis import (
    build_calculation_trace, calculate_pipe_characteristics, download_json, download_markdown,
    update_calculation_trace, update_input_units)
from tests.unittests.test_assessment import _input, pipe_data


def callback_args(data, clicks=1, theme='dark', pressure_unit='bar'):
    """Flatten the interface inputs into the callback's positional arguments."""
    value = lambda key: data[key]['Value']          # noqa: E731
    unit = lambda key: data[key]['Unit']            # noqa: E731
    return (
        clicks,
        value('Safety Class'),
        value('Sizing Accuracy Type'),
        value('Pipe Outer Diameter'), value('Pipe Wall Thickness'), value('SMTS'),
        value('Defect Length'), value('Defect Width'), value('Defect Depth'),
        unit('Defect Depth'),
        value('Defect Elevation'), value('Design Pressure'), value('Design Temperature'),
        value('Incidental to Design Pressure Ratio'),
        value('Accuracy'), value('Confidence Level'),
        value('Seawater Density'), value('Containment Density'), value('Elevation Reference'),
        value('Axial Stress'), value('Bending Stress'), value('Combined Stress'),
        value('Secondary Defect Length'), value('Secondary Defect Width'),
        value('Secondary Defect Depth'), unit('Secondary Defect Depth'),
        value('Secondary Defect Separation'),
        value('First Date'), value('Second Date'),
        theme,
        pressure_unit,
        None,   # previous report store: empty on a first run
    )


class TestAnalyseCallback:
    def test_returns_eight_outputs_with_a_report(self):
        result = calculate_pipe_characteristics(*callback_args(pipe_data()))
        assert len(result) == 9
        fig_depth, fig_pipe, fig_defect, analysis, evaluation, error_open, error, report, last_run = result

        assert fig_depth is not None and fig_pipe is not None and fig_defect is not None
        assert analysis is not None and evaluation is not None
        assert error_open is False and error == ''
        assert report is not None
        assert report['verdict']['acceptable'] is True
        assert report['results']['pressure_resistance_mpa'] == pytest.approx(17.172, abs=1e-3)
        # A successful run snapshots its inputs so a later change can be flagged
        # as stale rather than silently reusing the old verdict.
        assert last_run is not None
        assert last_run['outer_diameter'] == 812.8

    def test_reports_the_interaction_when_defects_combine(self):
        result = calculate_pipe_characteristics(*callback_args(pipe_data(**{
            'Secondary Defect Length': _input(150, 'mm'),
            'Secondary Defect Width': _input(50, 'mm'),
            'Secondary Defect Depth': _input(0.30, 't'),
            'Secondary Defect Separation': _input(100, 'mm'),
        })))
        report = result[7]
        assert report['defects'][-1]['combined'] is True

    def test_validation_error_surfaces_in_the_modal_and_no_report(self):
        data = pipe_data(**{'SMTS': _input(None, 'MPa')})
        result = calculate_pipe_characteristics(*callback_args(data))
        error_open, error, report = result[5], result[6], result[7]

        assert error_open is True
        assert 'SMTS' in error
        # A failed run must clear the store, otherwise the export buttons hand out
        # the previous assessment's numbers.
        assert report is None


class TestDownloadCallbacks:
    def test_markdown_download(self):
        report = calculate_pipe_characteristics(*callback_args(pipe_data()))[7]
        payload = download_markdown(1, report)
        assert payload['filename'].startswith('corrosion-assessment-')
        assert payload['filename'].endswith('.md')
        assert '# Pipeline Corrosion Assessment' in payload['content']

    def test_json_download_is_valid_json(self):
        report = calculate_pipe_characteristics(*callback_args(pipe_data()))[7]
        payload = download_json(1, report)
        assert payload['filename'].endswith('.json')
        parsed = json.loads(payload['content'])
        assert parsed['verdict']['acceptable'] is True

    def test_downloads_do_nothing_without_a_report(self):
        # no_update is the sentinel that leaves the browser alone
        for download in (download_markdown, download_json):
            assert download(1, None) is not None
            assert not isinstance(download(1, None), dict)


class TestUnitCallback:
    @pytest.mark.parametrize('depth_unit,accuracy_type,expected', [
        ('relative', 'relative', ('t', 't', 'fraction of t')),
        ('relative', 'absolute', ('t', 't', 'mm')),
        ('absolute', 'relative', ('mm', 'mm', 'fraction of t')),
        ('absolute', 'absolute', ('mm', 'mm', 'mm')),
    ])
    def test_depth_and_accuracy_units_are_independent(self, depth_unit, accuracy_type, expected):
        labels = update_input_units(depth_unit, accuracy_type, 0.25, depth_unit, 19.1)[:3]
        assert labels == expected

    def test_switching_to_millimetres_converts_the_value(self):
        # 0.25 t at t = 19.1 mm is 4.775 mm. Relabelling alone made it 0.25 mm.
        _, _, _, value, unit = update_input_units('absolute', 'relative', 0.25, 'relative', 19.1)
        assert value == pytest.approx(4.775, rel=1e-6)
        assert unit == 'absolute'

    def test_switching_back_to_fraction_restores_the_value(self):
        _, _, _, value, unit = update_input_units('relative', 'relative', 4.775, 'absolute', 19.1)
        assert value == pytest.approx(0.25, rel=1e-6)
        assert unit == 'relative'

    def test_round_trip_returns_the_original(self):
        _, _, _, mm, _ = update_input_units('absolute', 'relative', 0.30, 'relative', 19.1)
        _, _, _, fraction, _ = update_input_units('relative', 'relative', mm, 'absolute', 19.1)
        assert fraction == pytest.approx(0.30, rel=1e-6)

    def test_no_conversion_without_a_wall_thickness(self):
        _, _, _, value, _ = update_input_units('absolute', 'relative', 0.25, 'relative', None)
        assert value is no_update

    def test_no_conversion_when_the_unit_did_not_change(self):
        _, _, _, value, _ = update_input_units('absolute', 'relative', 0.25, 'absolute', 19.1)
        assert value is no_update


class TestCalculationTrace:
    def test_trace_lists_the_factors_with_their_clauses(self):
        report = calculate_pipe_characteristics(*callback_args(pipe_data()))[7]
        trace = build_calculation_trace(report, 'MPa')

        assert len(trace.children) == 2
        rendered = str(trace)
        # the factors actually used, not just their names
        assert f"{report['assessment']['gamma_d']:.4f}" in rendered
        assert f"{report['results']['pressure_resistance_mpa']:.3f}" in rendered
        # each with the clause it comes from
        for clause in ('Table 3-2', 'Tables 3-7, 3-8', 'Table 3-10', 'Tables 3-3 to 3-6', '§3.7.3.1'):
            assert clause in rendered

    def test_trace_includes_each_defect(self):
        report = calculate_pipe_characteristics(*callback_args(pipe_data(**{
            'Secondary Defect Length': _input(150, 'mm'),
            'Secondary Defect Width': _input(50, 'mm'),
            'Secondary Defect Depth': _input(0.30, 't'),
            'Secondary Defect Separation': _input(100, 'mm'),
        })))[7]
        rendered = str(build_calculation_trace(report, 'MPa'))
        assert 'Defect 1 (measured)' in rendered
        assert 'Defect 2 (measured)' in rendered
        assert 'Defect 3 (combined)' in rendered

    def test_trace_before_an_analysis_prompts_the_user(self):
        trace = update_calculation_trace(None)
        assert 'Run an analysis' in str(trace)


class TestUnitConversion:
    """Changing the pressure unit must convert the entry, not re-read it.

    Reinterpreting the number silently changed the physics of an untouched field:
    an assessment failing at 150 bar passed once the selector moved to psi.
    """

    def test_switching_unit_converts_the_entered_pressure(self):
        from src.pages.defect_analysis import convert_design_pressure
        from src.utils.units import PSI_PER_BAR

        value, unit = convert_design_pressure('psi', 'bar', 150.0)
        assert unit == 'psi'
        assert value == pytest.approx(150.0 * PSI_PER_BAR, abs=0.01)

    def test_round_trip_restores_the_original_pressure(self):
        from src.pages.defect_analysis import convert_design_pressure

        to_psi, _ = convert_design_pressure('psi', 'bar', 150.0)
        back_to_bar, unit = convert_design_pressure('bar', 'psi', to_psi)
        assert unit == 'bar'
        assert back_to_bar == pytest.approx(150.0, rel=1e-5)

    def test_same_unit_keeps_the_entered_value(self):
        from dash import no_update
        from src.pages.defect_analysis import convert_design_pressure

        value, unit = convert_design_pressure('bar', 'bar', 150.0)
        assert value is no_update
        assert unit == 'bar'
