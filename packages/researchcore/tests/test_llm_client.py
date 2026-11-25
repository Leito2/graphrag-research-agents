import pytest

from researchcore.llm import CloudPolicy, ConsentRequired, ExcludedContent, VaultAwareLLM, redact
from researchcore.testing import ScriptedLLM

SENSITIVE = ("Write to ana.perez@example.com or call +54 11 4567-8901. "
             "Dashboard: https://grafana.example.com/d/x?orgId=1&token=abc123secretvalue "
             "and key sk-proj-AbCdEfGhIjKlMnOpQrStUvWx12345.")


def client(consent=True, local_alias="smart_local", excluded=("Private/",)):
    llm = ScriptedLLM()
    policy = CloudPolicy(consent=consent, local_alias=local_alias)
    return llm, VaultAwareLLM(llm, policy, is_excluded=lambda path: path.startswith(excluded))


def test_req_21_vault_text_is_redacted_before_sending():
    llm, vault_llm = client()
    llm.queue("ok", "ok")
    vault_llm.complete("smart", [{"role": "user", "content": SENSITIVE}], carries_vault_text=True)
    sent = llm.calls[0]["messages"][0]["content"]
    for secret in ("ana.perez@example.com", "4567-8901", "abc123secretvalue", "sk-proj-AbCd"):
        assert secret not in sent
    assert "[EMAIL]" in sent and "[PHONE]" in sent and "token=[REDACTED]" in sent and "[SECRET]" in sent
    assert vault_llm.records[0].redactions == {"email": 1, "phone": 1, "url_secret": 1, "secret": 1}
    vault_llm.complete("fast", [{"role": "user", "content": SENSITIVE}], carries_vault_text=False)
    assert llm.calls[1]["messages"][0]["content"] == SENSITIVE              # only vault text is redacted


def test_the_redactor_leaves_technical_text_alone():
    text = "Python 3.12.1 (2024-10-07) on port 8080, IP 192.168.1.10, commit 4f9c2ab, `pip install x==1.2.3`."
    assert redact(text) == (text, {})


def test_req_22_every_call_records_alias_provider_model_and_tokens_without_text():
    llm, vault_llm = client()
    llm.queue("the answer about neo4j")
    vault_llm.complete("smart", [{"role": "user", "content": "what is neo4j?"}], carries_vault_text=True)
    record = vault_llm.records[0]
    who = (record.alias, record.provider, record.model, record.degraded)
    assert who == ("smart", "google", "gemma-4-31b-it", False)
    assert record.prompt_tokens == 3 and record.completion_tokens == 4
    assert "neo4j" not in repr(record)                                     # no vault or answer text


def test_req_23_vault_text_goes_to_the_local_alias_without_consent():
    llm, vault_llm = client(consent=False)
    llm.queue("a", "b")
    vault_llm.complete("smart", [{"role": "user", "content": "x"}], carries_vault_text=True)
    vault_llm.complete("fast", [{"role": "user", "content": "x"}], carries_vault_text=False)
    assert [call["alias"] for call in llm.calls] == ["smart_local", "fast"]
    assert vault_llm.records[0].alias == "smart_local"


def test_req_23_refused_when_no_local_alias():
    llm, vault_llm = client(consent=False, local_alias=None)
    with pytest.raises(ConsentRequired, match="VAULT_CLOUD_CONSENT"):
        vault_llm.complete("smart", [{"role": "user", "content": "x"}], carries_vault_text=True)
    assert llm.calls == []                                                 # nothing was sent


def test_req_24_excluded_note_text_is_refused():
    llm, vault_llm = client()
    with pytest.raises(ExcludedContent, match="Private/Diary.md"):
        vault_llm.complete("smart", [{"role": "user", "content": "x"}], carries_vault_text=True,
                           sources=["Area/Ok.md", "Private/Diary.md"])
    assert llm.calls == []


def test_req_09_the_untrusted_flag_reaches_the_wrapped_llm():
    llm, vault_llm = client()
    llm.queue("a", "b")
    vault_llm.complete("fast", [{"role": "user", "content": "x"}], carries_vault_text=False, untrusted=True)
    vault_llm.complete("fast", [{"role": "user", "content": "x"}], carries_vault_text=False)
    assert [call["untrusted"] for call in llm.calls] == [True, False]
