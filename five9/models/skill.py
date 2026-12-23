"""Skill resource class."""

from ..resources import Resource


class Skill(Resource):
    """A Five9 skill resource."""

    _id_field = "skillId"
