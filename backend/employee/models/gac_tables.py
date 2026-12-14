"""Core table definitions for the external read-only sources.

Only the columns the employee module actually reads are declared. The gac_*
tables live in two schemas of the same instance; recharge_list lives in the
management database (a different host), so it uses its own MetaData.
"""
from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
)

gac_metadata = MetaData()

user_company = Table(
    "user_company",
    gac_metadata,
    Column("id", BigInteger, primary_key=True),
    Column("user_id", BigInteger, nullable=False),
    Column("company_id", BigInteger, nullable=False),
    Column("create_time", DateTime),
    schema="gac_user",
)

company_info = Table(
    "company_info",
    gac_metadata,
    Column("company_id", BigInteger, primary_key=True),
    Column("company_name", String(255), nullable=False),
    Column("company_status", Integer),
    schema="gac_user",
)

user = Table(
    "user",
    gac_metadata,
    Column("user_id", BigInteger, primary_key=True),
    Column("user_name", String(32)),
    Column("phone", String(32)),
    schema="gac_user",
)

pay_sub_account = Table(
    "pay_sub_account",
    gac_metadata,
    Column("sub_account_id", BigInteger, primary_key=True),
    Column("sub_account_type", Integer, nullable=False),
    Column("user_id", BigInteger, nullable=False),
    Column("account_amount", Numeric(20, 2), nullable=False),
    Column("frozen_amount", Numeric(20, 2), nullable=False),
    schema="gac_pay",
)

journal = Table(
    "pay_sub_account_journal",
    gac_metadata,
    Column("id", BigInteger, primary_key=True),
    Column("user_id", BigInteger),
    Column("sub_account_type", Integer),
    Column("amount", Numeric(20, 2), nullable=False),
    Column("create_time", DateTime),
    Column("journal_desc", String(28)),
    schema="gac_pay",
)

company_balance = Table(
    "company_balance",
    gac_metadata,
    Column("company_id", BigInteger, primary_key=True),
    Column("amount_to_allocate", Numeric(20, 2), nullable=False),
    schema="gac_pay",
)

# Management database (default schema of the MGMT engine on a different host).
recharge_list = Table(
    "recharge_list",
    MetaData(),
    Column("user_id", Integer, primary_key=True),
    Column("recharge_amount", Integer, nullable=False),
)
