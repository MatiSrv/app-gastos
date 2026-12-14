from pydantic import BaseModel
from datetime import datetime


class LinkCodeOut(BaseModel):
    code: str
    expires_at: datetime
