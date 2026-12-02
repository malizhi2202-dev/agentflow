"""群成员增量结构：仅在随机 MySQL schema 中验证。"""
import unittest

from pymysql.err import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from models import Base
from models.agent import Agent
from models.conversation import Conversation
from models.conversation_member import ConversationMember, ConversationMemberState
from models.workspace import Workspace
from migrations import MIGRATIONS, DOWN, apply_migrations, RollbackNotSupported
from tests._mysql_harness import disposable_mysql_database
from tests.test_migrations import MySQLConnection, _columns


VERSION = "193_group_conversation_members"


class GroupMembersSchemaTests(unittest.TestCase):
    def setUp(self):
        self.scope = disposable_mysql_database()
        self.engine = self.scope.__enter__()
        self.conn = MySQLConnection(self.engine.raw_connection())
        self.conn.execute("CREATE TABLE agents (id INT PRIMARY KEY) ENGINE=InnoDB")
        self.conn.execute("INSERT INTO agents VALUES (1)")
        self.conn.execute("CREATE TABLE conversations (id INT PRIMARY KEY, "
                          "agent_id INT NOT NULL, owner_id VARCHAR(64) NOT NULL, "
                          "title VARCHAR(256)) ENGINE=InnoDB")
        self.conn.execute("INSERT INTO conversations VALUES (1, 1, 'alice', '旧私聊')")
        self.conn.commit()
        self.batch = [m for m in MIGRATIONS if m[0] == VERSION]
        self.assertEqual(len(self.batch), 1)

    def tearDown(self):
        self.conn.close()
        self.engine.dispose()
        self.scope.__exit__(None, None, None)

    def up(self):
        return apply_migrations(self.conn, "mysql", self.batch)

    def test_existing_and_new_conversations_default_direct(self):
        self.up()
        self.conn.execute("INSERT INTO conversations (id, agent_id, owner_id) VALUES (2, 1, 'bob')")
        self.assertEqual(self.conn.execute("SELECT kind FROM conversations ORDER BY id").fetchall(),
                         (("direct",), ("direct",)))
        self.assertFalse(Conversation.__table__.c.agent_id.nullable)
        self.assertEqual(Conversation.__table__.c.kind.server_default.arg, "direct")

    def test_up_is_reentrant_and_matches_model_columns(self):
        self.assertEqual(self.up(), [VERSION])
        self.assertEqual(self.up(), [])
        self.batch[0][2](self.conn, "mysql")
        self.batch[0][2](self.conn, "mysql")
        for cls in (ConversationMember, ConversationMemberState):
            self.assertEqual(_columns(self.conn, cls.__tablename__), set(cls.__table__.columns.keys()))

    def test_orm_create_defaults_and_membership_constraints(self):
        with disposable_mysql_database() as engine:
            Base.metadata.create_all(engine)
            with Session(engine) as db:
                workspace = Workspace(name="test", slug="test")
                db.add(workspace)
                db.flush()
                agent = Agent(name="test", owner_id="alice", workspace_id=workspace.id,
                              model_provider="openai", model_name="test", api_key_encrypted="")
                db.add(agent)
                db.flush()
                conversation = Conversation(agent_id=agent.id, owner_id="alice", workspace_id=workspace.id)
                db.add(conversation)
                db.flush()
                self.assertEqual(conversation.kind, "direct")
                self.assertEqual(conversation.to_dict()["kind"], "direct")
                member = ConversationMember(conversation_id=conversation.id, member_kind="user", user_id="alice")
                db.add(member)
                db.flush()
                state = ConversationMemberState(conversation_id=conversation.id, user_id="alice")
                db.add(state)
                db.commit()
                self.assertEqual(member.membership_version, 1)
                self.assertEqual(state.last_read_message_id, 0)
                self.assertFalse(state.muted)

    def test_identity_unique_and_exactly_one_kind(self):
        self.up()
        sql = ("INSERT INTO conversation_members "
               "(conversation_id, member_kind, user_id, agent_id) VALUES (%s,%s,%s,%s)")
        self.conn.execute(sql, (1, "user", "alice", None))
        self.conn.execute(sql, (1, "agent", None, 1))
        for row in ((1, "user", "alice", None), (1, "agent", None, 1),
                    (1, "user", None, None), (1, "agent", "bob", 1),
                    (1, "other", "bob", None)):
            with self.subTest(row=row), self.assertRaises((IntegrityError, OperationalError)):
                self.conn.execute(sql, row)

    def test_member_and_state_have_real_foreign_keys(self):
        self.up()
        with self.assertRaises(IntegrityError):
            self.conn.execute("INSERT INTO conversation_members "
                              "(conversation_id,member_kind,user_id) VALUES (99,'user','alice')")
        with self.assertRaises(IntegrityError):
            self.conn.execute("INSERT INTO conversation_members "
                              "(conversation_id,member_kind,agent_id) VALUES (1,'agent',99)")
        with self.assertRaises(IntegrityError):
            self.conn.execute("INSERT INTO conversation_member_states "
                              "(conversation_id,user_id) VALUES (1,'alice')")

    def test_per_user_state_is_independent_and_unique(self):
        self.up()
        for uid in ("alice", "bob"):
            self.conn.execute("INSERT INTO conversation_members "
                              "(conversation_id,member_kind,user_id) VALUES (1,'user',%s)", (uid,))
            self.conn.execute("INSERT INTO conversation_member_states "
                              "(conversation_id,user_id) VALUES (1,%s)", (uid,))
        self.conn.execute("UPDATE conversation_member_states SET last_read_message_id=42, muted=1 "
                          "WHERE user_id='alice'")
        self.assertEqual(self.conn.execute("SELECT user_id,last_read_message_id,muted "
                                           "FROM conversation_member_states ORDER BY user_id").fetchall(),
                         (("alice", 42, 1), ("bob", 0, 0)))
        with self.assertRaises(IntegrityError):
            self.conn.execute("INSERT INTO conversation_member_states "
                              "(conversation_id,user_id) VALUES (1,'alice')")

    def test_empty_down_preserves_private_conversation_and_is_reentrant(self):
        self.up()
        DOWN[VERSION](self.conn, "mysql")
        DOWN[VERSION](self.conn, "mysql")
        self.assertNotIn("kind", _columns(self.conn, "conversations"))
        self.assertEqual(self.conn.execute("SELECT owner_id,title FROM conversations").fetchone(),
                         ("alice", "旧私聊"))
        self.assertFalse(_columns(self.conn, "conversation_members"))
        self.assertFalse(_columns(self.conn, "conversation_member_states"))
        self.batch[0][2](self.conn, "mysql")
        self.assertEqual(self.conn.execute("SELECT kind FROM conversations").fetchone()[0], "direct")
        self.assertTrue(_columns(self.conn, "conversation_members"))

    def test_down_refuses_group_before_any_ddl(self):
        self.up()
        self.conn.execute("UPDATE conversations SET kind='group'")
        self.conn.commit()
        with self.assertRaises(RollbackNotSupported):
            DOWN[VERSION](self.conn, "mysql")
        self.assertIn("kind", _columns(self.conn, "conversations"))
        self.assertTrue(_columns(self.conn, "conversation_members"))
        self.assertTrue(_columns(self.conn, "conversation_member_states"))

    def test_down_refuses_members_even_without_group_kind(self):
        self.up()
        self.conn.execute("INSERT INTO conversation_members "
                          "(conversation_id,member_kind,user_id) VALUES (1,'user','alice')")
        self.conn.commit()
        with self.assertRaises(RollbackNotSupported):
            DOWN[VERSION](self.conn, "mysql")
        self.assertIn("kind", _columns(self.conn, "conversations"))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM conversation_members").fetchone()[0], 1)
        self.assertTrue(_columns(self.conn, "conversation_member_states"))

    def test_down_refuses_personal_state_before_any_ddl(self):
        self.up()
        self.conn.execute("INSERT INTO conversation_members "
                          "(conversation_id,member_kind,user_id) VALUES (1,'user','alice')")
        self.conn.execute("INSERT INTO conversation_member_states "
                          "(conversation_id,user_id,last_read_message_id) VALUES (1,'alice',42)")
        self.conn.commit()
        with self.assertRaises(RollbackNotSupported):
            DOWN[VERSION](self.conn, "mysql")
        self.assertEqual(self.conn.execute("SELECT last_read_message_id FROM conversation_member_states").fetchone()[0], 42)
        self.assertTrue(_columns(self.conn, "conversation_members"))
        self.assertIn("kind", _columns(self.conn, "conversations"))


if __name__ == "__main__":
    unittest.main()
