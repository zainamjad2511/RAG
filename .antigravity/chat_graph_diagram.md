# Chat Graph Architecture

The Chat Graph is built using LangGraph. Every time a user sends a message, the message enters the graph at the `START` node and follows the arrows until it reaches the `END` node. 

The `GraphState` is the shared memory that travels along these arrows, accumulating context (like the rewritten query, retrieved documents, and retry counts) as it goes.

## The Node Graph

```mermaid
flowchart TD
    %% Nodes
    START_NODE((User Input))
    QR[Query Rewriter]
    ORC{Orchestrator}
    RET[Retrieve from DB]
    RR[Rerank Results]
    EVAL{Evaluator Node}
    INC[Increment Retry]
    GEN[Generator]
    FALL[Fallback]
    END_NODE((Response))

    %% Edges
    START_NODE -->|Receives Chat History & Query| QR
    
    %% Routing from Rewriter
    QR -->|First Attempt| ORC
    
    %% Routing from Orchestrator
    ORC -->|Needs RAG - Yes| RET
    ORC -->|General Chat - No| GEN
    
    %% Linear RAG pipeline
    RET -->|Vector + BM25| RR
    RR -->|Top N Chunks| EVAL
    
    %% Routing from Evaluator
    EVAL -->|Docs Sufficient - Yes| GEN
    EVAL -->|Docs Insufficient - No| INC
    
    %% Retry Loop
    INC -->|Try a new search!| QR
    EVAL -->|Max Retries Reached!| FALL
    
    %% Final Outputs
    GEN --> END_NODE
    FALL --> END_NODE
```

---

## Example: A 3-Message Conversation

Here is how the graph processes an ongoing conversation. Notice how the path changes depending on the Orchestrator and Evaluator decisions!

### 💬 Message 1: "Hello there!"
*User simply greets the AI.*

1. **Query Rewriter**: Sees no previous history. Rewrites query as *"Hello there!"*
2. **Orchestrator**: Analyzes the query and decides **Needs RAG = False** (it is a standard greeting).
3. **Generator**: Takes the system prompt and generates *"Hello! How can I help you today?"*
4. **END**

### 💬 Message 2: "What is the monthly premium for dental?"
*User asks a direct, factual question.*

1. **Query Rewriter**: Rewrites query as *"What is the monthly premium for employee dental coverage?"*
2. **Orchestrator**: Analyzes the query and decides **Needs RAG = True** (factual lookup needed).
3. **Retrieve**: Searches ChromaDB and BM25 for chunks matching the query.
4. **Rerank**: Sorts the chunks, pushing the actual pricing tables to the top.
5. **Evaluator**: Reads the top chunks and decides **Docs Sufficient = True** (the exact price is visible in the text).
6. **Generator**: Looks at the chunks and writes *"The monthly premium for dental is $15 [doc-4]."*
7. **END**

### 💬 Message 3: "Who handles employee disputes?"
*User asks a complex question that fails on the first search.*

1. **Query Rewriter**: Rewrites query as *"Who handles employee disputes?"*
2. **Orchestrator**: Decides **Needs RAG = True**.
3. **Retrieve**: Searches DB.
4. **Rerank**: Sorts chunks.
5. **Evaluator**: Reads the chunks. It notices the chunks talk about "vacation time" and "parking", but nothing about disputes. It decides **Docs Sufficient = False**.
6. **Increment Retry**: Bumps the retry counter to 1.
7. **Query Rewriter (Loop!)**: Looks at what failed. Generates a new, broader query: *"Human resources contact OR employee conflict resolution policy."*
8. **Retrieve (Again)**: Skips the orchestrator (we already know we need RAG) and executes the new search.
9. **Rerank (Again)**: Sorts the new chunks.
10. **Evaluator (Again)**: Reads the new chunks. This time it finds the HR policy! Decides **Docs Sufficient = True**.
11. **Generator**: Writes *"Employee disputes are handled by the HR Director [doc-12]."*
12. **END**
