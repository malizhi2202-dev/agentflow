"""群触发和操作规则；不连接数据库，集成鉴权另行验证。"""
import unittest
from dataclasses import replace

from services.group_policy import GroupActor, RequestOwnership, dispatch_policy, can_act


class GroupPolicyTests(unittest.TestCase):
    def test_trigger_matrix(self):
        for mode in ("mention_only", "auto", "suggest"):
            for confirmed in (False, True):
                with self.subTest(mode=mode, confirmed=confirmed):
                    direct = dispatch_policy(mode, agent_mentioned=True, confirmed=confirmed)
                    self.assertEqual(direct.source, "explicit")
                    self.assertEqual(direct.execution_confirmation_satisfied, mode != "suggest" or confirmed)
                    self.assertEqual(direct.needs_confirmation, mode == "suggest" and not confirmed)
                    human = dispatch_policy(mode, human_mentioned=True, confirmed=confirmed)
                    self.assertEqual(human.source, "none")
                    self.assertFalse(human.execution_confirmation_satisfied)
                    followup = dispatch_policy(mode, linked_request=True, confirmed=confirmed)
                    self.assertEqual(followup.source, "followup")
                    self.assertEqual(followup.execution_confirmation_satisfied, mode != "suggest" or confirmed)
        self.assertEqual(dispatch_policy("mention_only").source, "none")
        self.assertEqual(dispatch_policy("auto").source, "infer")
        suggestion = dispatch_policy("suggest")
        self.assertEqual(suggestion.source, "infer")
        self.assertFalse(suggestion.execution_confirmation_satisfied)

    def test_explicit_agent_wins_over_people_and_followup(self):
        choice = dispatch_policy("suggest", agent_mentioned=True,
                                 human_mentioned=True, linked_request=True)
        self.assertEqual(choice.source, "explicit")
        self.assertFalse(choice.execution_confirmation_satisfied)

    def test_human_mention_does_not_trigger_agent_followup(self):
        for mode in ("mention_only", "auto", "suggest"):
            choice = dispatch_policy(mode, human_mentioned=True, linked_request=True, confirmed=True)
            self.assertEqual(choice.source, "none")
            self.assertFalse(choice.execution_confirmation_satisfied)

    def test_bad_policy_or_non_boolean_confirmation_is_rejected(self):
        for mode in (None, "", "unknown"):
            with self.assertRaises(ValueError):
                dispatch_policy(mode)
        with self.assertRaises(ValueError):
            dispatch_policy("suggest", confirmed="true")

    def setUp(self):
        self.actor = GroupActor("alice", "member", True, True, True)
        self.request = RequestOwnership("alice", "member", "bob", "carol")

    def test_requester_manager_owner_and_reviewer_roles(self):
        for action in ("edit_goal", "cancel", "reassign", "review"):
            self.assertTrue(can_act(action, self.actor, self.request), action)
            self.assertFalse(can_act(action, replace(self.actor, identity="bob"), self.request))
            self.assertTrue(can_act(action, replace(self.actor, identity="dave", manager=True), self.request))
        reviewer = replace(self.actor, identity="carol")
        self.assertTrue(can_act("review", reviewer, self.request))
        self.assertFalse(can_act("cancel", reviewer, self.request))
        owner = replace(self.actor, identity="bob")
        for action in ("progress", "submit", "request_help"):
            self.assertTrue(can_act(action, owner, self.request))
            self.assertFalse(can_act(action, self.actor, self.request))
        self.assertTrue(can_act("contribute", reviewer, self.request))

    def test_membership_and_resource_rejection_precede_manager(self):
        for field in ("workspace_member", "group_member", "resource_access"):
            actor = replace(self.actor, manager=True, **{field: False})
            for action in ("cancel", "review", "contribute", "claim", "accept_transfer"):
                self.assertFalse(can_act(action, actor, self.request), (field, action))
        self.assertFalse(can_act("review", replace(self.actor, identity=""), self.request))
        self.assertFalse(can_act("unknown", self.actor, self.request))

    def test_claim_and_transfer_require_actual_actor(self):
        unassigned = RequestOwnership("alice")
        self.assertTrue(can_act("claim", self.actor, unassigned))
        self.assertFalse(can_act("claim", self.actor, self.request))
        invited = replace(self.request, transfer_target_id="alice")
        self.assertTrue(can_act("accept_transfer", self.actor, invited))
        self.assertFalse(can_act("accept_transfer", replace(self.actor, identity="bob"), invited))
        self.assertFalse(can_act("accept_transfer", self.actor, unassigned))

    def test_agent_cannot_impersonate_a_human_even_with_same_id(self):
        agent = replace(self.actor, kind="agent", manager=True)
        for action in ("claim", "accept_transfer", "review", "edit_goal", "cancel", "reassign"):
            self.assertFalse(can_act(action, agent, replace(self.request, transfer_target_id="alice")))
        owned = RequestOwnership("alice", "agent", "alice")
        self.assertTrue(can_act("submit", agent, owned))
        self.assertFalse(can_act("submit", self.actor, owned))


if __name__ == "__main__":
    unittest.main()
