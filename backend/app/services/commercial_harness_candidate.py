"""Offline Pydantic AI worker for the optional protocol comparison; no provider credentials."""

import json
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: Literal["visit_preparation", "qualification"]
    citations: list[str]
    follow_up: list[str]


if __name__ == "__main__":
    fixture = Result.model_validate_json(sys.stdin.read(30000))
    agent = Agent(TestModel(custom_output_args=fixture.model_dump()), output_type=Result)
    output = agent.run_sync("Replay this fixed decision-review response without external tools.").output
    print(json.dumps(output.model_dump(), ensure_ascii=False))
