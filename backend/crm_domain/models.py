from __future__ import annotations

from crm_domain.attachments import models as attachments_models
from crm_domain.automations import models as automations_models
from crm_domain.contacts import models as contacts_models
from crm_domain.deals import models as deals_models
from crm_domain.dedup import models as dedup_models
from crm_domain.import_export import models as import_export_models
from crm_domain.pipelines import models as pipelines_models
from crm_domain.task_queue import models as task_queue_models
from crm_domain.tasks import models as tasks_models
from crm_domain.timeline import models as timeline_models
from crm_domain.webhooks import models as webhooks_models

MODEL_MODULES = (
    contacts_models,
    pipelines_models,
    deals_models,
    tasks_models,
    timeline_models,
    task_queue_models,
    attachments_models,
    import_export_models,
    dedup_models,
    webhooks_models,
    automations_models,
)


def register() -> None:
    for module in MODEL_MODULES:
        module.register()
