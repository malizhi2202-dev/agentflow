import unittest
from sqlalchemy.orm import Session,sessionmaker
from tests._mysql_harness import reset_mysql_test_engine
from models.agent import Agent
from models.token_budget import TokenBudgetAccount
from services.observability import TraceContext
from services.token_budgets import reserve,progress


class GlobalAgentBudgetTests(unittest.TestCase):
    def test_global_agent_lifetime_is_shared_across_workspaces_and_refreshes_old_sessions(self):
        engine=reset_mysql_test_engine()
        with Session(engine) as seed:
            agent=Agent(owner_id='alice',name='Global',model_provider='custom',model_name='test',api_key_encrypted='',
                workspace_id=None,total_tokens_used=100,token_hard_limit=1000)
            seed.add(agent);seed.commit();identity=agent.id
        factory=sessionmaker(bind=engine)
        with factory() as first,factory() as second:
            one=TraceContext(trace_id='a'*32,owner_id='alice',workspace_id=1,agent_id=identity)
            two=TraceContext(trace_id='b'*32,owner_id='alice',workspace_id=2,agent_id=identity)
            reserve(first,one,'first-workspace',initial=100);first.commit()
            reserve(second,two,'second-workspace',initial=100);second.commit()
            progress(first,'first-workspace',20);first.commit()
            progress(second,'second-workspace',30);second.commit()
            rows=second.query(TokenBudgetAccount).filter_by(scope_type='agent').all()
            self.assertEqual(len(rows),1)
            self.assertEqual((rows[0].used_tokens,rows[0].reserved_tokens),(150,150))
