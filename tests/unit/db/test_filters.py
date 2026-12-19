"""Filter dicts (`build_where`): rejected input and bound values. No database needed."""

import pytest

from concierge.db.repositories import SavedSearchRepository


@pytest.mark.parametrize(
    ("filters", "message"),
    [
        ({"colour": "red"}, "no column 'colour'"),
        ({"name__regex": ".*"}, "unknown lookup 'regex'"),
        ({"name__in": "abc"}, "'in' needs a list"),  # a string is not a list of values
        ({"name__not_in": 5}, "'not_in' needs a list"),
        ({"created_at__range": [1]}, "exactly two values"),
        ({"last_checked_at__isnull": "yes"}, "True or False"),
        ({"filters__contains": "x"}, "only on text columns"),  # JSONB: contains would mean @>
        ({"name__icontains": 5}, "needs a string"),
        ({"filters__id": 1}, "unknown lookup 'id'"),  # no traversal into JSON or relationships
    ],
)
def test_bad_filters_are_rejected_with_a_clear_message(filters, message):
    with pytest.raises(ValueError, match=message):
        SavedSearchRepository.build_where(filters)


def test_values_are_bound_parameters_not_sql_text():
    [condition] = SavedSearchRepository.build_where({"name": "x'; DROP TABLE holds; --"})
    compiled = condition.compile()
    assert "DROP" not in str(compiled)
    assert "x'; DROP TABLE holds; --" in compiled.params.values()


def test_every_lookup_is_documented_in_the_error_message():
    with pytest.raises(ValueError) as error:
        SavedSearchRepository.build_where({"name__nope": 1})
    assert all(name in str(error.value) for name in SavedSearchRepository.LOOKUPS)
