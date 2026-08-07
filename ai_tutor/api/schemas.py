from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: str = "api-user"
    thread_id: str | None = Field(default=None, max_length=200)


class LoginRequest(BaseModel):
    username: str
    password: str
