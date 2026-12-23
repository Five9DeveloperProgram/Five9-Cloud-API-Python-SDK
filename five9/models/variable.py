"""Variable and VariableGroup resource classes."""

from ..resources import Resource


class VariableGroup(Resource):
    """A group of call variables (e.g., 'Call', 'Agent', 'Custom')."""

    _id_field = "variableGroupId"


class Variable(Resource):
    """A call variable that can be collected on inbound calls."""

    _id_field = "variableId"
    # The official interaction-service spec identifies variables by type id.
    _id_aliases = ("variableTypeId",)

    @property
    def full_name(self) -> str:
        """Get the full variable name (e.g., 'Call.example_field')."""
        return self._data.get("fullName", "")
