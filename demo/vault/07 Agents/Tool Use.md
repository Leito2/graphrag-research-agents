---
tags: [rag, agents, rag/agents]
---
# Tool Use

Tool use lets a model call functions: search the vault, run a graph query, fetch a web page. The model returns the name of a tool and its arguments, the program runs it, and the result goes back into the conversation.

Design tips for tools in [[Agentic RAG]]:
- keep each tool small, with a clear name and a typed input;
- return short results and cap their size;
- make tools read-only unless writing is the point, and then require approval;
- return one-line errors, never stack traces;
- apply [[Access Control]] inside the tool, not in the prompt.

Protocols such as MCP give tools a standard shape so one tool server can be reused by many clients.

A tool that fetches web text brings untrusted input, see [[Prompt Injection]].

#rag/agents
