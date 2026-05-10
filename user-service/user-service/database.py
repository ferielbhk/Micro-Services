import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://postgres:postgres@user-db:5432/userdb",
)
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

#bind=engine : dire à la session quelle DB utiliser
#autocommit=False : Si une erreur survient avant commit() → tu fais rollback() et la DB reste intacte
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

#declarative_base() crée la classe mère de tous les modèles.
Base = declarative_base()
# apres cette declaration , on peut faire class User(Base):