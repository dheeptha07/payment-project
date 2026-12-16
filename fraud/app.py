"""Demonstration model trained on synthetic labels, not a real fraud detector."""
from fastapi import FastAPI
from pydantic import BaseModel, Field
from sklearn.linear_model import LogisticRegression
import numpy as np

app = FastAPI()
# Synthetic training examples; the score is illustrative and uncalibrated.
X = np.array([[10],[50],[100],[200],[500],[1000],[2000],[3000],[5000],[8000],[10000]], dtype=float)
y = np.array([0,0,0,0,0,0,0,1,1,1,1])
model = LogisticRegression().fit(np.log1p(X), y)

class Payment(BaseModel):
    amount_cents: int = Field(gt=0, le=1_000_000_000)

@app.get("/health")
def health():
    return {"status": "ok", "model": "synthetic-logistic-regression"}

@app.post("/score")
def score(payment: Payment):
    amount = payment.amount_cents / 100
    probability = float(model.predict_proba([[np.log1p(amount)]])[0, 1])
    # Independent rule guarantees that unusually large demo transfers are held.
    rule = payment.amount_cents >= 500_000
    flagged = rule or probability >= 0.8
    reason = "Amount rule" if rule else ("Synthetic model score" if flagged else "No rule triggered")
    return {"score": round(probability, 6), "flagged": flagged, "reason": reason}
