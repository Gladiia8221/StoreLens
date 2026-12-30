"""Independent manually inspected labels for generated scenes; controlled case from renderer."""
from .engine import *
def sk(b): return b+"-330" if b else None
WARM_ACT=[[M,N,S,None,R,L],[L,R,N,"UNKNOWN",M,S]]
COOL_ACT=[[N,N,L,None,M,S],[R,None,S,"UNKNOWN",L,M]]
WARM_EXPECT=[[M,N,S,S,L,R],[L,R,N,R,M,S]]
COOL_EXPECT=[[N,N,L,L,M,S],[R,R,S,N,L,M]]
def cases():
    return {
      "controlled":{"name":"受控渲染 · 3×8","file":"calibrated_shelf.jpg","rows":PLAN_ROWS,"actual":ACTUAL_ROWS,"products":CATALOG,"layout":LAYOUT,"group":"controlled"},
      "multi":{"name":"多规格生成货架 · 3×8","file":"simulated_store.png","rows":PHOTO_EXPECTED,"actual":PHOTO_ACTUAL,"products":PHOTO_CATALOG,"layout":PHOTO_LAYOUT,"group":"generated"},
      "warm":{"name":"暖光生成货架 · 2×6","file":"eval/warm.png","rows":WARM_EXPECT,"actual":WARM_ACT,"products":CATALOG,"layout":{"left":.035,"top":.02,"right":.965,"bottom":.99},"group":"generated"},
      "cool":{"name":"冷光生成货架 · 2×6","file":"eval/cool.png","rows":COOL_EXPECT,"actual":COOL_ACT,"products":CATALOG,"layout":{"left":.035,"top":.04,"right":.965,"bottom":.99},"group":"generated"},
    }
