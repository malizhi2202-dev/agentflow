"""Nullable group default Agent and durable grants on actual MySQL."""
import unittest

from pymysql.err import IntegrityError, OperationalError
from migrations import MIGRATIONS, DOWN, apply_migrations, RollbackNotSupported
from tests._mysql_harness import disposable_mysql_database
from tests.test_migrations import MySQLConnection, _columns

VERSION = '198_group_access_grants'


class GroupAccessSchemaTests(unittest.TestCase):
    def setUp(self):
        self.scope = disposable_mysql_database()
        self.engine = self.scope.__enter__()
        self.conn = MySQLConnection(self.engine.raw_connection())
        self.conn.execute('CREATE TABLE agents (id INT PRIMARY KEY) ENGINE=InnoDB')
        self.conn.execute('INSERT INTO agents VALUES (1)')
        self.conn.execute("CREATE TABLE conversations (id INT PRIMARY KEY, kind VARCHAR(16) NOT NULL "
                          "DEFAULT 'direct', agent_id INT NOT NULL, FOREIGN KEY (agent_id) REFERENCES agents(id)) ENGINE=InnoDB")
        self.conn.execute("INSERT INTO conversations VALUES (1,'direct',1)")
        self.conn.execute('CREATE TABLE conversation_members (id INT PRIMARY KEY, conversation_id INT NOT NULL, '
                          'agent_id INT NULL, UNIQUE KEY ux_conversation_members_agent (conversation_id,agent_id)) ENGINE=InnoDB')
        self.conn.commit()
        self.batch = [row for row in MIGRATIONS if row[0] == VERSION]

    def tearDown(self):
        self.conn.close()
        self.engine.dispose()
        self.scope.__exit__(None, None, None)

    def up(self):
        self.assertEqual(len(self.batch), 1)
        return apply_migrations(self.conn, 'mysql', self.batch)

    def assert_rejects(self, sql):
        with self.assertRaises((IntegrityError, OperationalError)):
            self.conn.execute(sql)

    def test_reentrant_up_null_group_and_nonnull_direct_constraint(self):
        from models.agent_grant import ConversationAgentGrant
        self.assertEqual(self.up(), [VERSION])
        self.assertEqual(self.up(), [])
        self.batch[0][2](self.conn, 'mysql')
        self.assertEqual(_columns(self.conn, 'conversation_agent_grants'),
                         set(ConversationAgentGrant.__table__.columns.keys()))
        self.conn.execute("INSERT INTO conversations VALUES (2,'group',NULL)")
        self.assert_rejects("INSERT INTO conversations VALUES (3,'direct',NULL)")
        self.assert_rejects("INSERT INTO conversations VALUES (4,'invalid',1)")
        self.assertEqual(self.conn.execute('SELECT agent_id FROM conversations WHERE id=1').fetchone()[0], 1)

    def test_empty_grants_down_preserves_private_data_and_can_up_again(self):
        self.up()
        DOWN[VERSION](self.conn, 'mysql')
        self.assertEqual(_columns(self.conn, 'conversation_agent_grants'), set())
        self.assertEqual(self.conn.execute('SELECT * FROM conversations').fetchall(), ((1, 'direct', 1),))
        self.assert_rejects("INSERT INTO conversations VALUES (2,'direct',NULL)")
        self.batch[0][2](self.conn, 'mysql')
        self.conn.execute("INSERT INTO conversations VALUES (2,'group',NULL)")

    def test_down_refuses_group_or_grants_before_any_ddl(self):
        self.up()
        self.conn.execute("INSERT INTO conversations VALUES (2,'group',NULL)")
        self.conn.commit()
        with self.assertRaises(RollbackNotSupported):
            DOWN[VERSION](self.conn, 'mysql')
        self.assertTrue(_columns(self.conn, 'conversation_agent_grants'))
        self.conn.execute('DELETE FROM conversations WHERE id=2')
        self.conn.execute('INSERT INTO conversation_members VALUES (1,1,1)')
        self.conn.execute("INSERT INTO conversation_agent_grants "
            "(conversation_id,agent_id,grantor_id,agent_owner_id,member_version) VALUES (1,1,'alice','alice',1)")
        self.conn.commit()
        with self.assertRaises(RollbackNotSupported):
            DOWN[VERSION](self.conn, 'mysql')
        self.assertTrue(_columns(self.conn, 'conversation_agent_grants'))
        self.conn.execute("INSERT INTO conversations VALUES (2,'group',NULL)")
        self.assert_rejects("INSERT INTO conversations VALUES (3,'direct',NULL)")

    def test_grant_fk_requires_actual_member_in_same_conversation(self):
        self.up()
        self.conn.execute("INSERT INTO conversations VALUES (2,'group',NULL)")
        self.conn.execute('INSERT INTO conversation_members VALUES (1,2,1)')
        sql = ("INSERT INTO conversation_agent_grants "
               "(conversation_id,agent_id,grantor_id,agent_owner_id,member_version) ")
        self.assert_rejects(sql + "VALUES (1,1,'alice','alice',1)")
        self.conn.execute(sql + "VALUES (2,1,'alice','alice',1)")
        self.assert_rejects(sql + "VALUES (2,1,'alice','alice',1)")
