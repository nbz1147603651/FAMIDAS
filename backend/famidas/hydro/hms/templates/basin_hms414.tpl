Subbasin: Subbasin-3
     Last Modified Date: 20 July 2015
     Last Modified Time: 17:37:42
     Canvas X: 580938.285
     Canvas Y: 4173933.423
     Label X: 16.0
     Label Y: 0.0
     Area: 2.17
     Downstream: Reach-2

     Discretization: None
     File: Castro_1.sqlite

     Canopy: None
     Allow Simultaneous Precip Et: No
     Plant Uptake Method: None

     Surface: None

     LossRate: Initial+Constant
     Percent Impervious Area: 10
     Initial Loss: 0.02
     Constant Loss Rate: 0.14

     Transform: Snyder
     Snyder Method: Standard
     Snyder Tp: 0.2
     Snyder Cp: 0.16

     Baseflow: Recession
     Recession Factor: 0.79
     Initial Flow/Area Ratio: 0.54
     Threshold Flow to Peak Ratio: 0.1
End:

Junction: Reach-2
     Last Modified Date: 16 September 2018
     Last Modified Time: 05:06:52
     Canvas X: 580929.720234528
     Canvas Y: 4170688.685628573
     From Canvas X: 580443.5133975411
     From Canvas Y: 4172395.1217018445
     Label X: -62.0
     Label Y: 4.0
     Downstream: West Branch

     Route: Modified Puls
     Initial Variable: Combined Inflow
     Number of Reaches: 4
     Storage Outflow Table Name: Table 1
     Channel Loss: None
End:
