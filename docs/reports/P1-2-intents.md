# Intent eval (router mode `auto`, model `qwen/qwen3-14b`)

## synthetic: 59/60 correct (98%)

Router model called for 14/60 messages (average 999 ms).

| message | got | expected | source |
|---|---|---|---|
| size L | product_detail | product_search, confused, out_of_scope, need_advice | rules |

## real Phase F: 55/55 correct (100%)

Router model called for 13/55 messages (average 1199 ms).

## Comparison: Intent eval (router mode `always`, model `qwen/qwen3-14b`)

### synthetic: 56/60 correct (93%)

Router model called for 60/60 messages (average 1647 ms).

| message | got | expected | source |
|---|---|---|---|
| đi công tác 5 ngày thì nên chọn size nào | need_advice | knowledge | llm |
| mình muốn thay bánh xe cho vali | product_detail | product_search | llm |
| mình mua bạn về được không | order | smalltalk, out_of_scope, identity | llm |
| mình lấy size 20 | order | product_search | llm |

### real Phase F: 49/55 correct (89%)

Router model called for 55/55 messages (average 1479 ms).

Misses (messages not shown: real customer data): need_advice instead of knowledge, product_detail instead of product_search, order instead of smalltalk, product_search instead of need_advice, confused instead of complaint, product_detail instead of need_advice

