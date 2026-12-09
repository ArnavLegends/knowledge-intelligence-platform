"""Choose and execute the most direct available intelligence strategy."""

import re
from dataclasses import replace
from functools import partial
from typing import Literal

from pydantic import BaseModel, Field

from app.core.exceptions import AppException
from app.services.agents import AgentMode, AgentOrchestrator, AgentRequest
from app.services.agents.models import ExecutionProfile
from app.services.documents.jobs import get_ingestion_jobs
from app.services.documents.metadata_store import DocumentMetadataStore
from app.services.intelligence.calculations import calculate
from app.services.intelligence.citations import REFERENCE, normalize_citations
from app.services.intelligence.conversations import Turn, live_sources
from app.services.intelligence.execution import ExecutionRecord, coverage, generation
from app.services.intelligence.intent import (
    Intent,
    classify,
    materially_ambiguous,
)
from app.services.rag.models import ContextItem, RAGRequest
from app.services.rag.service import RAGService

MODES = {
    Intent.DOCUMENT: AgentMode.DOCUMENT_SUMMARY,
    Intent.CORPUS: AgentMode.DOCUMENT_SUMMARY,
    Intent.COMPARISON: AgentMode.MULTI_DOC_COMPARISON,
    Intent.CONTRADICTION: AgentMode.CONTRADICTION_ANALYSIS,
    Intent.RELATIONSHIPS: AgentMode.MULTI_DOC_COMPARISON,
    Intent.QUALITY: AgentMode.DOCUMENT_ASSESSMENT,
}

ORDINALS = {"first": 0, "second": 1, "third": 2, "fourth": 3, "last": -1}
LOCAL_INTENTS = {
    Intent.CONVERSATIONAL,
    Intent.EXECUTION,
    Intent.INVENTORY,
    Intent.EXTERNAL,
}


def cited_sources(answer: str, sources: list[ContextItem]) -> list[ContextItem]:
    labels = {
        source.metadata.get("citation", f"Source {source.rank}"): source
        for source in sources
    }
    return [
        labels[label]
        for label in dict.fromkeys(REFERENCE.findall(normalize_citations(answer)))
        if label in labels
    ]


class TurnRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    document_ids: list[str] | None = Field(default=None, max_length=2000)
    profile: Literal["quick", "intelligent", "deep"] = "intelligent"
    replace_turn_id: str | None = Field(default=None, max_length=64)


class ChatService:
    def __init__(
        self, metadata: DocumentMetadataStore, rag: RAGService, agent: AgentOrchestrator
    ) -> None:
        self._metadata = metadata
        self._rag = rag
        self._agent = agent

    def respond(
        self, workspace_id: str, request: TurnRequest, history: list[Turn]
    ) -> Turn:
        question = request.message.strip()
        previous = next(
            (
                turn
                for turn in reversed(history)
                if turn.execution.intent not in LOCAL_INTENTS
                and turn.execution.status != "failed"
                and (
                    turn.execution.selected_document_ids
                    or turn.execution.strategy == "legacy_history"
                )
            ),
            None,
        )
        intent = classify(question, has_previous=previous is not None)
        documents = [
            doc
            for doc in self._metadata.list_documents(workspace_id, status=None)
            if doc["status"] not in {"deleted", "deleting"}
        ]
        active = {
            doc["document_id"]: doc for doc in documents if doc["status"] == "active"
        }
        request_scope = request.document_ids
        analytic = intent.kind in {Intent.ANALYTICS, Intent.MIXED}
        authorized_ids = set(active)
        if analytic and request_scope is not None:
            jobs = get_ingestion_jobs()
            for doc_id in set(request_scope) - authorized_ids:
                if jobs.get_dataset(workspace_id, doc_id):
                    authorized_ids.add(doc_id)
        if request_scope is not None:
            request_scope = list(
                dict.fromkeys(doc for doc in request_scope if doc in authorized_ids)
            )
        make_turn = partial(Turn, reconciled_document_ids=request_scope)
        stale_count = len(set(request.document_ids or ())) - len(request_scope or ())
        scope_notice = (
            f"{stale_count} selected document(s) are no longer searchable in this "
            "workspace and were removed from this request."
        )
        if active and materially_ambiguous(question, intent):
            kind = self._rag.classify_complex_request(question)
            if kind != intent.kind:
                intent = replace(intent, kind=kind, confidence=0.7)
        record = ExecutionRecord(
            intent=intent.kind,
            intent_confidence=intent.confidence,
            strategy="local_response",
            available_document_ids=[doc["document_id"] for doc in documents],
            reconciled_document_count=stale_count,
            limitations=[scope_notice] if stale_count else [],
        )
        if intent.kind == Intent.CONVERSATIONAL:
            answer = (
                "You’re welcome."
                if question.lower().startswith(("thank", "ok"))
                else "Hello. Ask me about this workspace’s documents or datasets."
            )
            return make_turn(question=question, answer=answer, execution=record)
        if intent.kind == Intent.EXECUTION:
            diagnostic = (
                previous.execution.model_copy(
                    update={
                        "execution_id": record.execution_id,
                        "historical_execution_id": previous.execution.execution_id,
                        "intent": intent.kind,
                        "intent_confidence": intent.confidence,
                        "strategy": "execution_explanation",
                        "reconciled_document_count": stale_count,
                        "limitations": [
                            *previous.execution.limitations,
                            *record.limitations,
                        ],
                    }
                )
                if previous
                else record
            )
            if previous and re.search(r"\bwhat evidence supports\b", question, re.I):
                authorized_sources = [
                    source
                    for source in cited_sources(
                        previous.answer, live_sources(previous, active)
                    )
                    if request_scope is None or source.document_id in request_scope
                ]
                if authorized_sources:
                    diagnostic.strategy = "prior_citation_review"
                    return make_turn(
                        question=question,
                        answer="These passages were cited in the earlier answer.",
                        sources=authorized_sources,
                        execution=diagnostic,
                    )
                return make_turn(
                    question=question,
                    answer=(
                        "The earlier citations are unavailable in the current scope. "
                        "Ask me to recheck the answer against the current documents."
                    ),
                    execution=diagnostic,
                )
            answer = (
                previous.execution.explain(
                    list_documents=bool(
                        re.search(
                            r"\b(?:which|list|name|show)\b.*\b(?:missing|omitted|skipped|excluded)\b",
                            question,
                            re.I,
                        )
                    )
                )
                if previous and previous.execution.strategy != "legacy_history"
                else (
                    "KIP searches selected workspace documents, cites its sources, "
                    "and runs deterministic calculations on supported datasets. "
                    "Ask about coverage after an analysis to see its execution record."
                )
            )
            return make_turn(question=question, answer=answer, execution=diagnostic)
        if intent.kind == Intent.INVENTORY:
            scoped = [
                doc
                for doc in documents
                if request_scope is None or doc["document_id"] in request_scope
            ]
            lines = [
                f"- {doc['filename']} "
                f"({'searchable' if doc['status'] == 'active' else doc['status']})"
                for doc in scoped[:60]
            ]
            count = sum(doc["status"] == "active" for doc in scoped)
            answer = f"{len(scoped)} documents available. {count} are searchable."
            if lines:
                answer += "\n\n" + "\n".join(lines)
            if len(scoped) > 60:
                answer += "\n\nThe document library shows the full inventory."
            return make_turn(question=question, answer=answer, execution=record)
        if intent.kind == Intent.EXTERNAL:
            return make_turn(
                question=question,
                answer=(
                    "I can verify information in this workspace. Upload a current "
                    "source if you want me to check the latest figures or facts."
                ),
                execution=record.model_copy(update={"status": "partial"}),
            )
        calculation = None
        calculated_answer = ""
        if analytic:
            calculation, calculated_answer = calculate(
                question, workspace_id, request_scope
            )
            if intent.kind == Intent.ANALYTICS or calculation is None or not active:
                record.strategy = "deterministic_analytics"
                record.status = (
                    "complete" if calculation and calculation.is_complete else "partial"
                )
                if calculation:
                    record.selected_document_ids = [calculation.document_id]
                    record.calculation_ids = [calculation.calculation_id]
                    if calculation.document_id in active:
                        record.document_generations = {
                            calculation.document_id: generation(
                                active[calculation.document_id]
                            )
                        }
                    record.limitations = calculation.warnings
                return make_turn(
                    question=question,
                    answer=calculated_answer,
                    execution=record,
                    calculations=[calculation] if calculation else [],
                )

        previous_active = (
            [
                doc_id
                for doc_id in previous.execution.selected_document_ids
                if doc_id in active
                and (request_scope is None or doc_id in request_scope)
            ]
            if previous
            else []
        )
        if intent.kind == Intent.TRANSFORM and previous:
            prior_sources = cited_sources(previous.answer, previous.sources)
            sources = [
                source
                for source in live_sources(previous, active)
                if source in prior_sources
                and (request_scope is None or source.document_id in request_scope)
            ]
            legacy = previous.execution.strategy == "legacy_history"
            if len(sources) != len(prior_sources) or (not sources and not legacy):
                return make_turn(
                    question=question,
                    execution=record.model_copy(update={"status": "partial"}),
                    answer=(
                        "Some evidence from the earlier answer is "
                        "unavailable or superseded "
                        "in the current scope. Ask me to recheck the earlier question "
                        "against the current documents."
                    ),
                )
            answer, _ = self._rag.revise(question, previous.answer, sources)
            cited = cited_sources(answer, sources)
            reused_ids = list(
                dict.fromkeys(
                    source.document_id for source in sources if source.document_id
                )
            )
            if legacy:
                answer = REFERENCE.sub("", normalize_citations(answer))
                record.limitations.append(
                    "Rephrased from an older answer whose citations cannot be verified."
                )
            execution = coverage(
                intent=intent.kind,
                intent_confidence=intent.confidence,
                strategy="prior_answer_transformation",
                documents=documents,
                selected=reused_ids,
                represented=reused_ids,
                cited=[source.document_id for source in cited if source.document_id],
                reused_document_ids=reused_ids,
                historical_execution_id=previous.execution.execution_id,
                reconciled_document_count=stale_count,
                limitations=record.limitations,
                status="partial" if legacy or (sources and not cited) else "complete",
            )
            return make_turn(
                question=question,
                answer=answer,
                sources=cited,
                execution=execution,
            )

        named = [
            doc_id
            for doc_id, doc in active.items()
            if doc["filename"].casefold() in question.casefold()
        ]
        ordinal = re.search(
            r"\b(first|second|third|fourth|last) (?:document|file|pdf)\b",
            question,
            re.I,
        )
        prior_order = (
            list(
                dict.fromkeys(
                    source.document_id
                    for source in cited_sources(previous.answer, previous.sources)
                    if source.document_id
                )
            )
            if previous
            else []
        )
        if previous and not prior_order:
            prior_order = (
                previous.execution.cited_document_ids
                or previous.execution.represented_document_ids
            )
        references = [doc_id for doc_id in prior_order if doc_id in previous_active]
        paired = re.search(r"\b(?:these|those|the same) two\b", question, re.I)
        single = re.search(
            r"\b(?:that (?:document|file|pdf)|your previous choice|the best one)\b",
            question,
            re.I,
        )
        if paired:
            references = [
                doc_id for doc_id in prior_order[:2] if doc_id in previous_active
            ]
        if single:
            references = [
                doc_id for doc_id in prior_order[:1] if doc_id in previous_active
            ]
        if ordinal and previous:
            position = ORDINALS[ordinal[1].casefold()]
            original = prior_order
            if len(original) > position:
                references = (
                    [original[position]]
                    if original[position] in previous_active
                    else []
                )
            else:
                references = []
        if previous and (ordinal or single or paired) and not references and not named:
            return make_turn(
                question=question,
                execution=record.model_copy(update={"status": "partial"}),
                answer=(
                    "The referenced document is unavailable in the current scope. "
                    "Choose a current document to continue."
                ),
            )
        continuing = previous and re.search(
            r"^(?:please )?(?:continue\b|(?:expand|review|assess)\b.*"
            r"\b(?:remaining|uncovered)\b)",
            question,
            re.I,
        )
        if continuing:
            references = [
                doc.document_id
                for doc in previous.execution.uncovered_documents
                if doc.document_id in active
            ]
            if not references:
                return make_turn(
                    question=question,
                    execution=record,
                    answer=(
                        "No searchable documents remain from that analysis. "
                        "You can ask a new question about the current library."
                    ),
                )
        scope = request_scope
        if scope is not None and analytic:
            scope = [doc_id for doc_id in scope if doc_id in active]
        asks_new = bool(
            previous
            and re.search(
                r"\b(?:new (?:files|documents)|newly (?:indexed|uploaded))\b",
                question,
                re.I,
            )
        )
        if asks_new:
            previous_inventory = set(previous.execution.workspace_ready_document_ids)
            scope = [
                doc_id
                for doc_id in (list(active) if scope is None else scope)
                if doc_id not in previous_inventory
            ]
            if intent.kind == Intent.FACTUAL:
                intent = replace(intent, kind=Intent.CORPUS, individual=True)
        if scope is None:
            scope = (
                named
                or (
                    references
                    if continuing or (intent.follow_up and not intent.corpus_scope)
                    else []
                )
                or None
            )
        elif named or ordinal or single or paired or continuing:
            requested_references = named or references
            scope = [doc_id for doc_id in scope if doc_id in requested_references]
        selected = list(active) if scope is None else scope
        if not selected:
            return make_turn(
                question=question,
                execution=record.model_copy(update={"status": "partial"}),
                answer=(
                    "There are no searchable documents in this scope. "
                    "Choose a ready document in the library or upload one."
                ),
            )
        if (
            intent.kind
            in {Intent.COMPARISON, Intent.CONTRADICTION, Intent.RELATIONSHIPS}
            and len(selected) < 2
        ):
            return make_turn(
                question=question,
                execution=record.model_copy(update={"status": "partial"}),
                answer="Choose at least two searchable documents for a comparison.",
            )
        topic = (
            previous.question
            if intent.follow_up and previous and not intent.corpus_scope
            else ""
        )
        retrieval_query = f"{question}\nSubject: {topic[:420]}" if topic else question
        if previous and previous_active and topic and not ordinal:
            # Carry identifiers only when both the answer and live sources contain them.
            prior_answer = previous.answer[:3200]
            coded_terms = re.findall(r"\b[A-Z]{2,12}[-_]\d[\w-]{1,40}\b", prior_answer)
            live_passages = " ".join(
                source.text[:800]
                for source in live_sources(previous, active)[:8]
                if source.document_id in previous_active
            )
            identifiers = list(
                dict.fromkeys(term for term in coded_terms if term in live_passages)
            )[:3]
            if identifiers:
                retrieval_query += "\nReferenced identifiers: " + ", ".join(identifiers)
        if continuing:
            retrieval_query = previous.question
        mode = MODES.get(intent.kind)
        original_intent = classify(previous.question) if continuing else None
        if continuing and previous:
            mode = MODES.get(original_intent.kind, mode)
        if mode:
            profile = {
                "quick": ExecutionProfile.QUICK,
                "intelligent": ExecutionProfile.INTELLIGENT,
                "deep": ExecutionProfile.DEEP_RESEARCH,
            }[request.profile]
            result = self._agent.run(
                AgentRequest(
                    task=retrieval_query[:2000],
                    mode=mode,
                    profile=profile,
                    document_ids=selected,
                    summary_style="individual"
                    if (original_intent or intent).individual
                    else "combined",
                ),
                workspace_id,
            )
            sources = [
                ContextItem(
                    rank=int(item.evidence_id[1:]),
                    chunk_id=item.chunk_id,
                    document_id=item.document_id,
                    filename=item.filename,
                    text=item.content[:3200],
                    score=item.score,
                    metadata={**item.metadata, "citation": item.evidence_id},
                )
                for item in result.evidence
            ]
            execution = result.execution or record
            execution = execution.model_copy(
                update={
                    "intent": (original_intent or intent).kind,
                    "intent_confidence": intent.confidence,
                    "reconciled_document_count": stale_count,
                    "limitations": [*execution.limitations, *record.limitations],
                }
            )
            if scope is None and execution.coverage_required:
                pending = [
                    doc["document_id"]
                    for doc in documents
                    if doc["document_id"] not in active
                ]
                if pending:
                    execution = coverage(
                        intent=execution.intent,
                        intent_confidence=execution.intent_confidence,
                        strategy=execution.strategy,
                        documents=documents,
                        selected=[*selected, *pending],
                        candidates=execution.candidate_document_ids,
                        examined=execution.examined_document_ids,
                        attempted=execution.attempted_document_ids,
                        retrieved=execution.retrieved_document_ids,
                        represented=execution.represented_document_ids,
                        cited=execution.cited_document_ids,
                        assessed=execution.represented_document_ids
                        if mode == AgentMode.DOCUMENT_ASSESSMENT
                        else [],
                        coverage_required=True,
                        status="failed" if execution.status == "failed" else "partial",
                        limitations=[
                            *execution.limitations,
                            f"{len(pending)} selected document(s) await indexing.",
                        ],
                        provider_status=execution.provider_status,
                        timings=execution.timings,
                        execution_id=execution.execution_id,
                        reasons={
                            doc.document_id: doc.reason
                            for doc in execution.uncovered_documents
                        },
                    )
            if mode == AgentMode.DOCUMENT_ASSESSMENT:
                sources = cited_sources(result.report, sources)
            return make_turn(
                question=question,
                answer=result.report,
                sources=sources,
                execution=execution,
                calculations=result.calculations,
            )

        try:
            response = self._rag.answer(
                RAGRequest(
                    query=retrieval_query,
                    synthesis_question=(
                        f"{question}\nExplain what the documents support. "
                        "The requested calculation is provided separately."
                        if calculation
                        else question
                    ),
                    adaptive_retrieval=True,
                    profile=request.profile,
                    workspace_id=workspace_id,
                    document_ids=scope,
                )
            )
        except AppException as exc:
            if exc.status_code not in {429, 500, 502, 503, 504}:
                raise
            execution = coverage(
                intent=intent.kind,
                intent_confidence=intent.confidence,
                strategy="factual_retrieval",
                documents=documents,
                selected=selected,
                status="failed",
                limitations=[exc.message, *record.limitations],
                reconciled_document_count=stale_count,
                reasons={
                    doc_id: "The failed run did not confirm coverage."
                    for doc_id in selected
                },
                provider_status={"request": exc.code},
            )
            answer = f"{exc.message} Retry this question to continue."
            if calculation:
                execution.calculation_ids.append(calculation.calculation_id)
                answer = f"{calculated_answer}\n\n{answer}"
            return make_turn(
                question=question,
                answer=answer,
                execution=execution,
                calculations=[calculation] if calculation else [],
            )
        execution = response.execution or coverage(
            intent=intent.kind,
            strategy="factual_retrieval",
            documents=documents,
            selected=selected,
            retrieved=[
                source.document_id for source in response.sources if source.document_id
            ],
        )
        execution.intent_confidence = intent.confidence
        execution.reconciled_document_count = stale_count
        execution.limitations.extend(record.limitations)
        sources = [
            source.model_copy(update={"text": source.text[:3200]})
            for source in response.sources
        ]
        if calculation:
            execution.strategy = "mixed_document_and_deterministic_analytics"
            execution.intent = intent.kind
            execution.calculation_ids.append(calculation.calculation_id)
            execution.limitations.extend(calculation.warnings)
            if not calculation.is_complete:
                execution.status = "partial"
        return make_turn(
            question=question,
            answer=f"{calculated_answer}\n\n{response.answer}"
            if calculation
            else response.answer,
            sources=sources,
            execution=execution,
            calculations=[calculation] if calculation else [],
        )
