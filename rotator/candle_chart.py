"""Signed derivative OHLC chart with zero axis and sample-aware tooltips."""
import tkinter as tk
from .derivatives import CANDLE_SECONDS
from .dashboard import timestamp

PANEL='#121d2b'
TEXT='#e7edf5'
MUTED='#8d9db1'
BORDER='#243448'
GREEN='#51d6a0'
RED='#ff8796'

class DerivativeChart(tk.Canvas):
    def __init__(self,parent,units):
        super().__init__(parent,bg=PANEL,highlightthickness=0,height=130)
        self.units=units
        self.bars=[]
        self.now=0
        self.interval_seconds=CANDLE_SECONDS
        self.points=[]
        self.bind('<Configure>',lambda event:self.draw())
        self.bind('<Motion>',self.hover)
        self.bind('<Leave>',lambda event:self.delete('hover'))

    def render(self,bars,now,interval_seconds=CANDLE_SECONDS):
        self.bars,self.now=bars,now
        self.interval_seconds=interval_seconds
        self.draw()

    def draw(self):
        self.delete('all')
        self.points=[]
        w,h=self.winfo_width(),self.winfo_height()
        left,right,top,bottom=78,w-16,10,h-25
        if not self.bars or right<=left:
            self.create_text(w/2,h/2,text='Loading completed five-minute samples…',fill=MUTED,font=('DejaVu Sans',9))
            return
        low=min(0,min(float(b.low) for b in self.bars))
        high=max(0,max(float(b.high) for b in self.bars))
        pad=max((high-low)*.12,.000001)
        low,high=low-pad,high+pad
        def y(v): return bottom-(float(v)-low)/(high-low)*(bottom-top)
        self.create_line(left,y(0),right,y(0),fill=MUTED,dash=(3,3))
        for value,label in [(high,f'{high:+.3g}'),(0,'0'),(low,f'{low:+.3g}')]:
            self.create_text(left-7,y(value),text=label,fill=MUTED,anchor='e',font=('DejaVu Sans',8))
        width=max(1,min(7,(right-left)/(86400/self.interval_seconds)*.60))
        for bar in self.bars:
            stamp=max(self.now-86400,min(self.now,bar.start+self.interval_seconds/2))
            x=left+(stamp-(self.now-86400))/86400*(right-left)
            color=GREEN if bar.close>=bar.open else RED
            self.create_line(x,y(bar.high),x,y(bar.low),fill=color,width=1)
            a,b=y(bar.open),y(bar.close)
            if abs(a-b)<1:
                self.create_line(x-width/2,a,x+width/2,a,fill=color,width=2)
            else:
                self.create_rectangle(x-width/2,min(a,b),x+width/2,max(a,b),fill=color,outline=color)
            self.points.append((x,bar))
        self.create_text(left,bottom+15,text='−24h',fill=MUTED,anchor='w',font=('DejaVu Sans',8))
        self.create_text(right,bottom+15,text='now',fill=MUTED,anchor='e',font=('DejaVu Sans',8))
        self.create_text((left+right)/2,bottom+15,text=self.units+f'   ·   {self.interval_seconds//60}m candles',fill=MUTED,font=('DejaVu Sans',8))

    def hover(self,event):
        self.delete('hover')
        if not self.points:
            return
        x,bar=min(self.points,key=lambda item:abs(item[0]-event.x))
        self.create_line(x,8,x,self.winfo_height()-25,fill=TEXT,dash=(2,2),tags='hover')
        label=(f'{timestamp(bar.start)} ET   O {bar.open:+.3g}   H {bar.high:+.3g}   '
               f'L {bar.low:+.3g}   C {bar.close:+.3g}   ({bar.count} samples)')
        self.create_rectangle(4,1,self.winfo_width()-4,23,fill='#0f1825',outline=BORDER,tags='hover')
        self.create_text(10,12,text=label,fill=TEXT,anchor='w',font=('DejaVu Sans',8),tags='hover')
