from sqlalchemy.orm import Session

from models.customer import Customer


def get_customer(session: Session, customer_id: str) -> Customer | None:
    return session.get(Customer, customer_id)
