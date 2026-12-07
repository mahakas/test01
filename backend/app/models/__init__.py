"""ORM models. Imported so Alembic autogenerate sees every table."""

from app.models.agents import (  # noqa: F401
    AgentDefinition,
    AgentExecutionTrace,
    AgentToolBinding,
)
from app.models.extraction import (  # noqa: F401
    ExtractedChart,
    ExtractedFormula,
    ExtractedTable,
)
from app.models.rag import (  # noqa: F401
    DocumentChunk,
    RagBenchmarkCase,
)
from app.models.credits import (  # noqa: F401
    AiCreditLedger,
    AiCreditWallet,
    CreditConversionRule,
    ModelPricingCatalog,
)
from app.models.auth import (  # noqa: F401
    BillingSettings,
    LegacyAdminSession,
    OtpCode,
    PaymentTransaction,
    Plan,
    TokenUsageLog,
    User,
    UserFile,
    UserSession,
)
from app.models.chat import ChatSession  # noqa: F401
from app.models.chat import (  # noqa: F401
    ChatMessage,
    ChatMessageAttachment,
    ChatMessageCitation,
    ChatMessagePart,
)
from app.models.phase10 import LearningEvent, Phase10BackfillCheckpoint  # noqa: F401
from app.models.curriculum import (  # noqa: F401
    AcademicYear,
    Book,
    BookCurriculumLink,
    BookPage,
    BookPageObjective,
    CurriculumUnit,
    EducationBranch,
    EducationCycle,
    FieldOfStudy,
    Grade,
    IngestionReviewDecision,
    LearningObjective,
    LearningEvidence,
    Major,
    ObjectivePrerequisite,
    Subject,
)
from app.models.exam import ExamSession  # noqa: F401
from app.models.concepts import ConceptLink  # noqa: F401
from app.models.learner_memory import LearnerMemory  # noqa: F401
from app.models.phase6 import (  # noqa: F401
    AudioCacheEntry,
    LivingBookCache,
    Notebook,
    NotebookBlock,
)
from app.models.phase5 import (  # noqa: F401
    AdminActionLog,
    DeepSolveSession,
    MasteryBookSettings,
    MasteryChapterProgress,
    MistakeBankItem,
    QuizValidationLog,
)
from app.models.flashcards import (  # noqa: F401
    Flashcard,
    FlashcardDeck,
    FlashcardReview,
    FlashcardStudySession,
)
from app.models.podcast import (  # noqa: F401
    PodcastEpisode,
    PodcastFeedback,
    PodcastQuestion,
    PodcastSegment,
)
from app.models.catalog import (  # noqa: F401
    CatalogCourseTextbook,
    CatalogImportRun,
    CatalogSource,
    CatalogTextbook,
    EducationGround,
    ProgramAvailability,
    StudentAcademicProfile,
)
from app.models.capabilities import (  # noqa: F401
    Capability,
    KbIngestionJob,
    Skill,
    SkillVersion,
    SourceFigure,
)
from app.models.governance import (  # noqa: F401
    AiAuditLog,
    AnswerFeedback,
    AiProvider,
    FeatureModelRoute,
    UserQuota,
)
from app.models.rbac import Permission, Role, RolePermission  # noqa: F401
from app.models.widgets import (  # noqa: F401
    RoleDefaultWidgetConfig,
    UserDashboardLayout,
    WidgetDefinition,
)
from app.models.verification import (  # noqa: F401
    AnswerVerificationLog,
    AnswerVerificationPolicy,
)
from app.models.learning_sciences import (  # noqa: F401
    BktSkillState,
    ExamRubric,
    QuestionBankItem,
)
from app.models.roles_hub import (  # noqa: F401
    Assignment,
    AssignmentSubmission,
    Classroom,
    ClassroomMember,
    Notification,
    NotificationDelivery,
    ParentStudentLink,
    StudyExamTarget,
    StudyPlan,
    StudyPlanTask,
)
from app.models.sms_wallet import (  # noqa: F401
    SmsDeliveryLog,
    SmsLedger,
    SmsTariffRule,
    SmsWallet,
)
from app.models.parent_school import (  # noqa: F401
    ParentSchoolCourse,
    ParentSchoolLesson,
    ParentSchoolProgress,
)

__all__ = [
    "Grade",
    "Major",
    "Book",
    "BookPage",
    "EducationCycle",
    "EducationBranch",
    "FieldOfStudy",
    "AcademicYear",
    "Subject",
    "BookCurriculumLink",
    "CurriculumUnit",
    "LearningObjective",
    "LearningEvidence",
    "ObjectivePrerequisite",
    "BookPageObjective",
    "ExamSession",
    "ChatSession",
    "ChatMessage",
    "ChatMessagePart",
    "ChatMessageCitation",
    "ChatMessageAttachment",
    "LearningEvent",
    "Phase10BackfillCheckpoint",
    "FlashcardDeck",
    "Flashcard",
    "FlashcardReview",
    "Plan",
    "BillingSettings",
    "User",
    "OtpCode",
    "PaymentTransaction",
    "TokenUsageLog",
    "UserSession",
    "LegacyAdminSession",
    "UserFile",
    "AiProvider",
    "FeatureModelRoute",
    "UserQuota",
    "AiAuditLog",
    "AnswerFeedback",
    "Capability",
    "Skill",
    "SkillVersion",
    "KbIngestionJob",
    "SourceFigure",
    "WidgetDefinition",
    "RoleDefaultWidgetConfig",
    "UserDashboardLayout",
    "AgentDefinition",
    "AgentToolBinding",
    "AgentExecutionTrace",
    "ExtractedFormula",
    "ExtractedTable",
    "ExtractedChart",
    "DocumentChunk",
    "RagBenchmarkCase",
    "ModelPricingCatalog",
    "CreditConversionRule",
    "AiCreditWallet",
    "AiCreditLedger",
    "AnswerVerificationPolicy",
    "AnswerVerificationLog",
    "BktSkillState",
    "ExamRubric",
    "QuestionBankItem",
    "Classroom",
    "ClassroomMember",
    "Assignment",
    "AssignmentSubmission",
    "ParentStudentLink",
    "StudyPlan",
    "StudyPlanTask",
    "StudyExamTarget",
    "Notification",
    "NotificationDelivery",
    "SmsWallet",
    "SmsLedger",
    "SmsDeliveryLog",
    "SmsTariffRule",
    "ParentSchoolCourse",
    "ParentSchoolLesson",
    "ParentSchoolProgress",
]
