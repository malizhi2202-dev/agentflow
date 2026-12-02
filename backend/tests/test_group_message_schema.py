"""群消息身份、引用与提及：真实 MySQL 约束和兼容迁移。"""
import json
import unittest

from pymysql.err import IntegrityError, OperationalError
from models.message import Message
from models.message_mention import MessageMention
from migrations import MIGRATIONS, DOWN, apply_migrations, RollbackNotSupported, m193_group_conversation_members
from tests._mysql_harness import disposable_mysql_database
from tests.test_migrations import MySQLConnection, _columns


VERSION = "197_group_message_identity"


class GroupMessageSchemaTests(unittest.TestCase):
    def setUp(self):
        self.scope = disposable_mysql_database()
        self.engine = self.scope.__enter__()
        self.conn = MySQLConnection(self.engine.raw_connection())
        self.conn.execute("CREATE TABLE agents (id INT PRIMARY KEY) ENGINE=InnoDB")
        self.conn.execute("INSERT INTO agents VALUES (1)")
        self.conn.execute("CREATE TABLE conversations (id INT PRIMARY KEY, owner_id VARCHAR(64), "
                          "channel_type VARCHAR(32), kind VARCHAR(16) NOT NULL DEFAULT 'direct') ENGINE=InnoDB")
        self.conn.execute("INSERT INTO conversations VALUES "
                          "(1,'alice','web','direct'),(2,'bob','web','direct'),"
                          "(3,'alice','web','group'),(4,'alice','feishu','direct')")
        self.conn.execute("CREATE TABLE messages (id INT AUTO_INCREMENT PRIMARY KEY, "
                          "conversation_id INT NOT NULL, role VARCHAR(16) NOT NULL, "
                          "content TEXT NOT NULL, quick_actions_json JSON NULL) ENGINE=InnoDB")
        self.conn.execute("INSERT INTO messages (id,conversation_id,role,content) VALUES "
                          "(1,1,'user','私聊'),(2,1,'agent','回答'),(3,3,'user','群输入'),"
                          "(4,4,'user','渠道输入'),(5,2,'user','另一私聊')")
        self.conn.execute("UPDATE messages SET quick_actions_json=%s WHERE id=2",
                          (json.dumps([{"label": "继续", "prompt": "继续分析"}]),))
        m193_group_conversation_members(self.conn, "mysql")
        self.conn.commit()
        self.batch = [row for row in MIGRATIONS if row[0] == VERSION]
        self.assertEqual(len(self.batch), 1)

    def tearDown(self):
        self.conn.close()
        self.engine.dispose()
        self.scope.__exit__(None, None, None)

    def up(self):
        return apply_migrations(self.conn, "mysql", self.batch)

    def direct_only(self):
        self.conn.execute("DELETE FROM messages WHERE conversation_id=3")
        self.conn.execute("DELETE FROM conversations WHERE id=3")
        self.conn.commit()

    def assert_structure_retained(self):
        self.assertTrue({"sender_user_id", "reply_to_message_id", "client_message_id"}
                        <= _columns(self.conn, "messages"))
        self.assertTrue(_columns(self.conn, "message_mentions"))
        self.assertEqual(json.loads(self.conn.execute(
            "SELECT quick_actions_json FROM messages WHERE id=2").fetchone()[0])[0]["label"], "继续")

    def test_backfill_only_known_web_private_authors_and_preserve_actions(self):
        self.up()
        self.assertEqual(self.conn.execute("SELECT sender_user_id FROM messages ORDER BY id").fetchall(),
                         (("alice",), (None,), (None,), (None,), ("bob",)))
        self.assert_structure_retained()
        self.conn.execute("UPDATE messages SET sender_user_id='actual-human' WHERE id=1")
        self.batch[0][2](self.conn, "mysql")
        self.assertEqual(self.conn.execute("SELECT sender_user_id FROM messages WHERE id=1").fetchone()[0],
                         "actual-human")

    def test_migration_and_model_columns_reentrant(self):
        self.assertEqual(self.up(), [VERSION])
        self.assertEqual(self.up(), [])
        self.batch[0][2](self.conn, "mysql")
        self.assertEqual(_columns(self.conn, "message_mentions"), set(MessageMention.__table__.columns.keys()))
        message = Message(conversation_id=1, role="user", content="正文", sender_user_id="alice",
                          reply_to_message_id=1, client_message_id="ClientA",
                          quick_actions_json=[{"label": "继续", "prompt": "继续"}])
        result = message.to_dict()
        self.assertEqual(result["sender_user_id"], "alice")
        self.assertEqual(result["reply_to_message_id"], 1)
        self.assertEqual(result["client_message_id"], "ClientA")
        self.assertEqual(result["quick_actions"][0]["label"], "继续")

    def test_idempotency_is_sender_and_conversation_scoped_case_sensitive(self):
        self.up()
        sql = ("INSERT INTO messages (conversation_id,role,content,sender_user_id,client_message_id) "
               "VALUES (%s,'user','test',%s,%s)")
        for row in ((1,"alice","KEY"),(1,"alice","key"),(1,"bob","KEY"),(2,"alice","KEY")):
            self.conn.execute(sql, row)
        with self.assertRaises(IntegrityError):
            self.conn.execute(sql, (1,"alice","KEY"))
        for _ in range(2):
            self.conn.execute(sql, (1,None,None))

    def test_idempotency_key_requires_human_sender(self):
        self.up()
        sql = ("INSERT INTO messages (conversation_id,role,content,sender_user_id,client_message_id) "
               "VALUES (1,%s,'test',%s,%s)")
        for row in (("user",None,"key"),("user","","key"),
                    ("agent","alice","key"),("user","alice","")):
            with self.subTest(row=row), self.assertRaises((IntegrityError, OperationalError)):
                self.conn.execute(sql, row)

    def test_reply_must_reference_same_conversation(self):
        self.up()
        self.conn.execute("UPDATE messages SET reply_to_message_id=1 WHERE id=2")
        with self.assertRaises(IntegrityError):
            self.conn.execute("UPDATE messages SET reply_to_message_id=5 WHERE id=2")
        with self.assertRaises(IntegrityError):
            self.conn.execute("UPDATE messages SET reply_to_message_id=999 WHERE id=2")

    def test_mention_requires_message_and_member_from_same_conversation(self):
        self.up()
        self.conn.execute("INSERT INTO conversation_members (id,conversation_id,member_kind,user_id) "
                          "VALUES (1,3,'user','alice'),(2,2,'user','bob')")
        sql = "INSERT INTO message_mentions (conversation_id,message_id,target_member_id) VALUES (%s,%s,%s)"
        self.conn.execute(sql, (3,3,1))
        for row in ((3,3,1),(3,3,2),(3,5,1),(3,3,999)):
            with self.subTest(row=row), self.assertRaises(IntegrityError):
                self.conn.execute(sql, row)

    def test_empty_down_up_preserves_private_history_and_quick_actions(self):
        self.up()
        self.direct_only()
        DOWN[VERSION](self.conn, "mysql")
        DOWN[VERSION](self.conn, "mysql")
        self.assertNotIn("sender_user_id", _columns(self.conn, "messages"))
        self.assertIn("quick_actions_json", _columns(self.conn, "messages"))
        self.assertEqual(self.conn.execute("SELECT content FROM messages WHERE id=1").fetchone()[0], "私聊")
        self.batch[0][2](self.conn, "mysql")
        self.assertEqual(self.conn.execute("SELECT sender_user_id FROM messages WHERE id=1").fetchone()[0], "alice")

    def test_down_refuses_new_message_data_before_any_ddl(self):
        self.up()
        self.direct_only()
        changes = (("reply_to_message_id",1,2),("client_message_id","key",1),
                   ("sender_user_id","actual-human",1),("sender_user_id","external-human",4))
        for field,value,message_id in changes:
            with self.subTest(field=field, message_id=message_id):
                old = self.conn.execute(f"SELECT {field} FROM messages WHERE id=%s", (message_id,)).fetchone()[0]
                self.conn.execute(f"UPDATE messages SET {field}=%s WHERE id=%s", (value,message_id))
                with self.assertRaises(RollbackNotSupported):
                    DOWN[VERSION](self.conn,"mysql")
                self.assert_structure_retained()
                self.conn.execute(f"UPDATE messages SET {field}=%s WHERE id=%s", (old,message_id))

    def test_down_refuses_group_or_mentions(self):
        self.up()
        with self.assertRaises(RollbackNotSupported):
            DOWN[VERSION](self.conn,"mysql")
        self.assert_structure_retained()
        self.direct_only()
        self.conn.execute("INSERT INTO conversation_members (id,conversation_id,member_kind,user_id) "
                          "VALUES (1,1,'user','alice')")
        self.conn.execute("INSERT INTO message_mentions (conversation_id,message_id,target_member_id) VALUES (1,1,1)")
        with self.assertRaises(RollbackNotSupported):
            DOWN[VERSION](self.conn,"mysql")
        self.assert_structure_retained()

    def test_legacy_private_delete_has_no_new_references(self):
        self.up()
        self.conn.execute("DELETE FROM messages WHERE conversation_id=1")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM messages WHERE conversation_id=1").fetchone()[0],0)


if __name__ == "__main__":
    unittest.main()
