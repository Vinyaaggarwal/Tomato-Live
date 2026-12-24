from pydantic import BaseModel, Field


class PaymentWebhookData(BaseModel):
    order_id: str
    amount: float = Field(gt=0)


class PaymentWebhookEvent(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    type: str = Field(min_length=1, max_length=64)
    data: PaymentWebhookData


class MockPayRequest(BaseModel):
    order_id: str
