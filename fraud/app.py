"""Synthetic, illustrative fraud scoring. Not suitable for real payments."""
from fastapi import FastAPI
from pydantic import BaseModel, Field
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import numpy as np

app = FastAPI()


class Payment(BaseModel):
    # Legacy names are retained: one stored cent is interpreted as one paisa.
    amount_cents: int = Field(gt=0, le=1_000_000_000)
    recent_count: int = Field(default=0, ge=0)
    known_recipient: bool = False
    history_count: int = Field(default=0, ge=0)
    history_mean_cents: float = Field(default=0, ge=0, allow_inf_nan=False)


def features(p):
    """Use a recent average only when enough completed history exists."""
    has_history = p.history_count >= 3 and p.history_mean_cents > 0
    ratio = p.amount_cents / p.history_mean_cents if has_history else 1.0
    return [np.log1p(p.amount_cents / 100), min(p.recent_count, 100),
            int(not p.known_recipient), np.log1p(min(ratio, 100)), int(has_history)]


# Illustrative synthetic examples, deliberately not evidence of model quality.
# Labels are generated from artificial assumptions, not actual fraud outcomes.
rng = np.random.default_rng(42)
training = []
labels = []
for _ in range(4000):
    amount = int(rng.choice([rng.integers(100, 200_000), rng.integers(200_000, 900_001)]))
    count = int(rng.integers(0, 16))
    known = bool(rng.integers(0, 2))
    history_count = int(rng.choice([0, 1, 3, 8]))
    mean = float(rng.integers(1_000, 150_000)) if history_count else 0.0
    p = Payment(amount_cents=amount, recent_count=count, known_recipient=known,
                history_count=history_count, history_mean_cents=mean)
    ratio = amount / mean if history_count >= 3 and mean else 1.0
    label = int(amount >= 500_000 or count >= 10 or
                (history_count >= 3 and ratio >= 5 and not known and amount >= 100_000))
    training.append(features(p))
    labels.append(label)
model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=42))
model.fit(training, labels)


@app.get('/health')
def health():
    return {'status': 'ok', 'model': 'synthetic-context-logistic-regression'}


@app.post('/score')
def score(p: Payment):
    probability = float(model.predict_proba([features(p)])[0, 1])
    if p.amount_cents >= 500_000:
        reason = 'Amount rule'
    elif p.recent_count >= 10:
        reason = 'High payment frequency'
    elif probability >= 0.8:
        reason = 'Synthetic model score'
    else:
        reason = 'No rule triggered'
    return {'score': round(probability, 6), 'flagged': reason != 'No rule triggered', 'reason': reason}
