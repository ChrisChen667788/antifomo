"""Request-local handover register. Object identities never leave the reducer."""

from dataclasses import dataclass, field

from enterprise_responsibility import Owner


@dataclass
class Task:
    label: str
    origin: int
    part: int
    owner: Owner | None
    subject: str
    status: str
    condition: str = ""
    supplier: str = ""
    alternative: int = 0
    parent: int = 0

    def open_for(self, focus):
        return (
            self.status not in {"closed", "satisfied"}
            and self.owner != Owner.EXTERNAL
            and (not focus or not self.owner or self.owner in focus)
        )

    def public(self):
        return {
            "label": self.label,
            "origin": self.origin,
            "part": self.part,
            "owner": self.owner.value if self.owner else "未指定",
            "status": self.status,
            "condition": self.condition,
        }


@dataclass
class Register:
    tasks: list[Task] = field(default_factory=list)
    changed: set[str] = field(default_factory=set)
    recent: list[Task] = field(default_factory=list)

    def find(self, label, subject="", supplier="", owner=None):
        return [
            t
            for t in self.tasks
            if t.label == label
            and (not subject or t.subject == subject)
            and (not supplier or t.supplier == supplier)
            and (not owner or t.owner in (None, owner))
        ]

    def apply(
        self,
        label,
        action,
        part,
        owner=None,
        subject="",
        *,
        supplier="",
        condition="",
        source=None,
        all_matching=False,
        alternative=0,
        parent=0,
    ):
        """Resolve a reference before changing state. Never guess among peers."""
        if condition:
            # A receipt is issued by the supplier, not the employee chasing it.
            matches = self.find(label, subject, supplier)
        else:
            actor = source if action == "transfer" else owner
            matches = self.find(label, subject, owner=actor)
            if not matches and not source and action == "resume":
                matches = self.find(label, subject)
            if not matches and subject:
                unnamed = self.find(label, owner=actor)
                if len(unnamed) == 1 and not unnamed[0].subject and action != "start":
                    matches = unnamed
        if len(matches) > 1 and not all_matching:
            # Reassert the individually known open work after ambiguous feedback.
            if action in {"close", "satisfy"}:
                self.changed.add(label)
            return []
        if action == "transfer" and not owner:
            return []
        if not matches:
            if action == "transfer" and self.find(label, subject):
                return []  # an outdated source cannot reassign someone else's work
            if action == "satisfy" or (condition and not subject):
                return []
            if action == "close" and self.find(label, subject):
                return []
            task = Task(
                label,
                part,
                part,
                owner,
                subject,
                "active",
                condition,
                supplier,
                alternative,
                parent,
            )
            self.tasks.append(task)
            matches = [task]
        for task in matches:
            if action == "start" and task.status in {"closed", "satisfied"}:
                continue  # a reference alone cannot undo a cancellation
            if action == "transfer" and task.status in {"closed", "satisfied"}:
                continue
            if action in {"resume", "transfer", "start"} and owner:
                task.owner = owner
            task.subject = task.subject or subject
            task.part = part
            if action == "satisfy":
                task.status = "satisfied"
                if task.alternative:
                    for other in self.tasks:
                        if other.alternative == task.alternative and other is not task:
                            other.part, other.status = part, "closed"
            elif action == "close":
                task.status = "closed"
                # Only work created exclusively for this change follows its closure.
                if label == "scope":
                    for child in self.tasks:
                        if child.parent == task.origin:
                            child.status, child.part = "closed", part
                            self.changed.add(child.label)
            elif task.owner == Owner.EXTERNAL:
                task.status = "external"
            elif task.condition:
                task.status = "waiting"
            elif action == "transfer":
                task.status = "transferred"
            elif action == "resume" or task.status != "transferred":
                task.status = "active"
            if action != "start" or task.status == "external":
                self.changed.add(label)
        return matches
