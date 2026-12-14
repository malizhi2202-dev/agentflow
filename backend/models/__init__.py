"""ORM 模型基类."""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


from models.tool import Tool  # noqa: E402, F401
from models.agent_tool import AgentTool  # noqa: E402, F401
from models.runtime_registry import RuntimeRegistry  # noqa: E402, F401
from models.runtime_model_discovery import RuntimeModelRequest, RuntimeModelCatalog  # noqa: E402, F401
from models.runtime_update import RuntimeUpdateRequest  # noqa: E402, F401
from models.runtime_local_skill import RuntimeLocalSkillRequest  # noqa: E402, F401
from models.runtime_executor import RuntimeExecutor  # noqa: E402, F401
from models.automation import (  # noqa: E402, F401
    Automation,
    AutomationCollaborator,
    AutomationTrigger,
    AutomationRun,
    AutomationDelivery,
    RuleVersion,
)
from models.workflow import Workflow, WorkflowSnapshot  # noqa: E402, F401
from models.agent import Agent  # noqa: E402, F401
from models.agent_grant import ConversationAgentGrant  # noqa: E402, F401
from models.knowledge_source import KnowledgeSource  # noqa: E402, F401
from models.knowledge_mount import (  # noqa: E402, F401
    AgentKnowledgeSourceMount,
    ProjectKnowledgeSourceMount,
)
from models.agent_memory import AgentMemory  # noqa: E402, F401
from models.memory_space import (MemorySpace, MemorySpaceEntry, MemorySpaceDocument,
    MemorySpaceDocumentChunk, AgentMemorySpaceMount)  # noqa: E402, F401
from models.channel_config import ChannelConfig  # noqa: E402, F401
from models.channel_webhook_receipt import ChannelWebhookReceipt  # noqa: E402, F401
from models.conversation import Conversation  # noqa: E402, F401
from models.conversation_member import ConversationMember, ConversationMemberState  # noqa: E402, F401
from models.chat_agent_pin import ChatAgentPin  # noqa: E402, F401
from models.message import Message  # noqa: E402, F401
from models.conversation_media import ConversationAttachment, ConversationAttachmentCleanup  # noqa: E402, F401
from models.message_mention import MessageMention  # noqa: E402, F401
from models.group_request import GroupRequest  # noqa: E402, F401
from models.group_routing import GroupPolicy, GroupRoutingRule  # noqa: E402, F401
from models.chat_run import ChatRun  # noqa: E402, F401
from models.conversation_swarm import ConversationSwarm, ConversationSwarmMember  # noqa: E402, F401
from models.chat_draft_restore import ChatDraftRestore  # noqa: E402, F401
from models.channel_outbound_delivery import ChannelOutboundDelivery  # noqa: E402, F401
from models.chat_event import ChatEvent  # noqa: E402, F401
from models.metrics import MetricRaw  # noqa: E402, F401
from models.project import Project, ProjectMember  # noqa: E402, F401
from models.project_resource import ProjectResource  # noqa: E402, F401
from models.project_file_operation import ProjectFileOperation  # noqa: E402, F401
from models.task_source_context import WorkItemSourceContext  # noqa: E402, F401
from models.comment_attachment import WorkItemCommentAttachment  # noqa: E402, F401
from models.role_custom import CustomRole  # noqa: E402, F401
from models.orchestration import (  # noqa: E402, F401
    OrchestrationInstance,
    TopologySnapshot,
    OrchestrationTemplate,
    SceneRun,
    SceneNodeRun,
    SceneNodeToolReceipt,
    TraceSpan,
)
from models.agent_probe import AgentProbe  # noqa: E402, F401
from models.agent_probe_latest import AgentProbeLatest  # noqa: E402, F401
from models.scheduler_queue import SchedulerQueue  # noqa: E402, F401
from models.domain import Domain  # noqa: E402, F401
from models.human_approval import HumanApproval  # noqa: E402, F401
from models.knowledge_tag import KnowledgeTag, KnowledgeSourceTag  # noqa: E402, F401
from models.scheduled_task import ScheduledTask  # noqa: E402, F401
from models.session import SessionToken, PatToken, CliLoginGrant  # noqa: E402, F401
from models.alert import Alert  # noqa: E402, F401
from models.attribution import DomainAttributionPolicy  # noqa: E402, F401
from models.declarative import ChangeLog, ResourceCondition  # noqa: E402, F401
from models.rsi import (  # noqa: E402, F401
    BreakerState,
    ExecLedger,
    GoldenSet,
    Memory,
    AgentRsiMemoryMount,
    RSIMemoryRunSnapshot,
    ProbeEvidence,
    PromotionReview,
    Proposal,
    RsiSwitch,
    SurfaceManifest,
)
from models.teams import (  # noqa: E402, F401
    Squad,
    SquadMember,
    Team,
    TeamMember,
    TeamAgentMember,
)
from models.collab import (  # noqa: E402, F401
    InboxItem,
    MentionTarget,
    WorkItem,
    WorkItemPin,
    WorkItemPullRequest,
    WorkItemReaction,
    WorkItemComment,
    WorkItemCommentReaction,
    WorkItemActionReceipt,
    WorkItemRun,
    WorkItemRunLease,
    WorkItemStatusEvent,
    WorkItemSubscription,
)
from models.requirement_spec import RequirementSpec  # noqa: E402, F401
from models.resource_acl import ResourceAclGrant  # noqa: E402, F401
from models.decision import DecisionAuditLog, DecisionModel, DecisionModelVersion, FinetuneBatch  # noqa: E402, F401
from models.task_attachment import TaskAttachment, TaskAttachmentCleanup  # noqa: E402, F401
from models.source_context_object_intent import SourceContextObjectIntent  # noqa: E402, F401
from models.task_saved_view import TaskSavedView  # noqa: E402, F401
from models.task_view_preference import TaskViewPreference  # noqa: E402, F401
from models.feedback import Feedback  # noqa: E402, F401
from models.task_identifier_config import TaskIdentifierConfig  # noqa: E402, F401
from models.workspace import Workspace, WorkspaceMember  # noqa: E402, F401
from models.workspace_invitation import WorkspaceInvitation  # noqa: E402, F401
from models.workspace_share_link import WorkspaceShareLink  # noqa: E402, F401
from models.workspace_file_cleanup import WorkspaceFileCleanup  # noqa: E402, F401
from models.agent_upload_cleanup import AgentUploadCleanup  # noqa: E402, F401
from models.workspace_mcp import WorkspaceMcpServer, AgentWorkspaceMcp  # noqa: E402, F401
from models.workspace_runtime_profile import WorkspaceRuntimeProfile  # noqa: E402, F401
from models.plugin_package import (  # noqa: E402, F401
    PluginPackage, PluginPackageVersion, PluginPackageFile, PluginInstallation,
    PluginInstallationSecret,
)
from models.quick_action import QuickAction  # noqa: E402, F401
from models.task_metadata import (  # noqa: E402, F401
    TaskLabel,
    WorkItemLabelLink,
    TaskPropertyDefinition,
    WorkItemPropertyValue,
)
from models.task_status import TaskStatusCatalog  # noqa: E402, F401
from models.execution_event import ExecutionEvent  # noqa: E402, F401
from models.contact import ContactPreference, PeerMessage  # noqa: E402, F401
from models.personal_channel import PersonalChannel, PersonalEvent  # noqa: E402, F401
from models.im_binding import ImBinding  # noqa: E402, F401
from models.user import AppUser, AuditLog  # noqa: E402, F401
from models.notification_preference import NotificationPreference  # noqa: E402, F401
from models.decision import DecisionModel, DecisionModelVersion, FinetuneBatch  # noqa: E402, F401
from models.finetune_source_consent import FinetuneSourceConsent  # noqa: E402, F401
from models.finetune_artifact_cleanup import FinetuneArtifactCleanup  # noqa: E402, F401
from models.finetune_training_label import FinetuneTrainingLabel  # noqa: E402, F401
from models.client_usage import ClientUsageDaily  # noqa: E402, F401
from models.instance_telemetry import InstanceTelemetryState  # noqa: E402, F401
from models.cluster import (  # noqa: E402, F401
    ClusterLease,
    RateLimitWindow,
    ReconcileState,
    WatcherOffset,
)
from models.group_model_connection import GroupModelConnection, GroupAgentModelGrant  # noqa: E402, F401
from models.group_route_job import GroupRouteJob  # noqa: E402, F401
from models.group_decision import GroupDecision  # noqa: E402, F401
from models.group_run_handoff import GroupRunHandoff  # noqa: E402, F401
from models.task_group_binding import TaskGroupBinding  # noqa: E402, F401

from models.l0_checkpoint import L0Checkpoint  # noqa: E402, F401
from models.memory_pipeline import MemoryRunCheckpoint, MaterializationCursor, MemoryLineage  # noqa: E402, F401
from models.skill_draft import SkillDraft  # noqa: E402, F401
from models.delivery import DeliveryPolicy, DeliveryDecision  # noqa: E402, F401
from models.token_budget import TokenBudgetAccount, TokenBudgetReservation, TokenBudgetCharge, TokenBudgetMutex, TokenContextCheckpoint, TokenSkillInvocation  # noqa: E402, F401
from models.task_execution_policy import TaskExecutionPolicy  # noqa: E402, F401
from models.execution_progress_outbox import ExecutionProgressOutbox  # noqa: E402, F401
from models.run_write_scope import RunWriteScope  # noqa: E402, F401
from models.decision_runtime import DecisionInvocation, GroupDecisionBinding, DecisionPair  # noqa: E402, F401
