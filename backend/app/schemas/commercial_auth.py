from pydantic import BaseModel, ConfigDict, Field, SecretStr


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=160)
    password: SecretStr = Field(min_length=1, max_length=1024, repr=False)


class MembershipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(pattern=r"^(viewer|reviewer|editor)$")
