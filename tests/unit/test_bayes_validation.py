"""Inference rejects unknown states and models."""

import pytest
from study_planner.bayes import describe_network, evaluate, tables_for


def test_evaluate_rejects_invalid_states():
    with pytest.raises(ValueError, match="three concepts"):
        evaluate(("easy", "easy"), (None, None, None), "later", "low")
    with pytest.raises(ValueError, match="easy or hard"):
        evaluate(("easy", "easy", "medium"), (None, None, None), "later", "low")
    with pytest.raises(ValueError, match="low or high"):
        evaluate(("easy", "easy", "easy"), ("maybe", None, None), "later", "low")
    with pytest.raises(ValueError, match="near or later"):
        evaluate(("easy", "easy", "easy"), (None, None, None), "soon", "low")
    with pytest.raises(ValueError, match="low or high"):
        evaluate(("easy", "easy", "easy"), (None, None, None), "later", "medium")


def test_unknown_model_is_rejected():
    with pytest.raises(ValueError, match="Unknown model"):
        tables_for("experimental")
    with pytest.raises(ValueError, match="Unknown model"):
        describe_network("experimental")
