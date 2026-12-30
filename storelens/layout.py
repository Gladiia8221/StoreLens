"""Guarded regular grid boundary suggestion, not automatic detection or perspective correction."""
import numpy as np
from PIL import Image

def suggest(image,rows,cols,prior):
    im=image.convert("L");im.thumbnail((1000,1000));a=np.asarray(im,dtype=np.float32)/255
    # Mean absolute transitions along axis, excluding peripheral 8%.
    def fit(axis,n,lo,hi):
        if n<3:return (lo,hi,{"status":"insufficient_internal_seams","matched":0,"required":2})
        arr=a if axis=="x" else a.T
        arr=arr[int(arr.shape[0]*.08):max(int(arr.shape[0]*.92),1),:]
        grad=np.abs(np.diff(arr,axis=1)).mean(axis=0)
        length=arr.shape[1];step=(hi-lo)/n
        peaks=[]
        for i in range(1,n):
            expected=lo+i*step;k=round(expected*length)
            half=max(3,round(step*length*.16));left=max(1,k-half);right=min(len(grad),k+half+1)
            if right<=left:continue
            win=grad[left:right];j=int(np.argmax(win))+left
            # Reject textured or uniform images without coherent line evidence.
            if grad[j] >= max(.035,float(np.median(win))*3.0):peaks.append((i,(j+.5)/length,float(grad[j])))
        needed=max(2,int(np.ceil((n-1)*.70)))
        if len(peaks)<needed:return lo,hi,{"status":"weak_seams","matched":len(peaks),"required":needed}
        xx=np.array([v[0] for v in peaks]);yy=np.array([v[1] for v in peaks]);m,b=np.polyfit(xx,yy,1)
        predict=m*xx+b;err=float(np.max(abs(predict-yy)))
        new_lo=float(b);new_hi=float(b+m*n)
        if not (0<=new_lo<new_hi<=1 and abs(m-step)<=step*.10 and abs(new_lo-lo)<=step*.18 and abs(new_hi-hi)<=step*.18 and err<=step*.06):
            return lo,hi,{"status":"inconsistent_seams","matched":len(peaks),"required":needed}
        return round(new_lo,4),round(new_hi,4),{"status":"suggested","matched":len(peaks),"required":needed,"max_residual":round(err,5)}
    left,right,x=fit("x",cols,prior["left"],prior["right"])
    top,bottom,y=fit("y",rows,prior["top"],prior["bottom"])
    return {"layout":{"left":left,"top":top,"right":right,"bottom":bottom},"axes":{"x":x,"y":y},
        "warning":"仅在原网格附近寻找规则分隔线；弱证据保留原值。不识别倾斜、遮挡或透视；必须人工核对后使用。"}
